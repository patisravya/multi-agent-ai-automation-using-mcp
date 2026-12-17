"""Celery background tasks for workflow execution and scheduled triggers."""

import asyncio
import uuid

from app.db.session import SessionLocal
from app.workers.celery_app import celery_app


@celery_app.task(bind=True, name="agentflow.execute_workflow")
def execute_workflow_task(
    self,
    *,
    execution_id: str,
    workflow_id: str,
    workspace_id: str,
    user_id: str | None = None,
    force_mock: bool = False,
) -> dict:
    from app.db.models import Execution, Workflow, Workspace
    from app.workflows.executor import execute_workflow_definition

    with SessionLocal() as db:
        ex = db.query(Execution).filter(Execution.id == uuid.UUID(execution_id)).first()
        wf = db.query(Workflow).filter(Workflow.id == uuid.UUID(workflow_id)).first()
        ws = db.query(Workspace).filter(Workspace.id == uuid.UUID(workspace_id)).first()
        if ex is None or wf is None or ws is None:
            return {"status": "failed", "error": "Execution, workflow, or workspace not found"}
        if ex.status == "cancelled":
            return {"status": "cancelled"}

        result = asyncio.run(
            execute_workflow_definition(
                db,
                execution=ex,
                workflow=wf,
                workspace=ws,
                actor_user_id=uuid.UUID(user_id) if user_id else None,
                force_mock=force_mock,
            )
        )
        return {"execution_id": str(result.id), "status": result.status}


def enqueue_workflow_execution(
    *,
    execution_id: str,
    workflow_id: str,
    workspace_id: str,
    user_id: str | None = None,
    force_mock: bool = False,
) -> str:
    """Dispatch workflow execution to Celery/Redis, or run eagerly in local test mode if Redis is unreachable."""
    try:
        async_result = execute_workflow_task.delay(
            execution_id=execution_id,
            workflow_id=workflow_id,
            workspace_id=workspace_id,
            user_id=user_id,
            force_mock=force_mock,
        )
        return str(async_result.id)
    except Exception:
        # Local dev fallback when Redis broker is not running
        local_id = f"local-eager-{uuid.uuid4().hex[:10]}"
        execute_workflow_task.apply(
            kwargs={
                "execution_id": execution_id,
                "workflow_id": workflow_id,
                "workspace_id": workspace_id,
                "user_id": user_id,
                "force_mock": force_mock,
            }
        )
        return local_id


@celery_app.task(name="agentflow.poll_due_schedules")
def poll_due_schedules() -> dict:
    """Celery Beat periodic task dispatching enabled schedules whose next_run_at has elapsed."""
    from datetime import datetime, timedelta, timezone

    from app.db.models import Execution, Schedule, Workflow

    now = datetime.now(timezone.utc)
    dispatched = 0
    with SessionLocal() as db:
        due = (
            db.query(Schedule)
            .filter(
                Schedule.is_enabled.is_(True),
                (Schedule.next_run_at.is_(None)) | (Schedule.next_run_at <= now),
            )
            .all()
        )
        for sched in due:
            wf = db.query(Workflow).filter(Workflow.id == sched.workflow_id).first()
            if wf is None:
                continue
            execution = Execution(
                workspace_id=sched.workspace_id,
                workflow_id=wf.id,
                status="queued",
                trigger_type="schedule",
                input_payload=sched.input_payload,
                current_step=f"schedule:{sched.name}",
            )
            db.add(execution)
            sched.last_run_at = now
            sched.next_run_at = now + timedelta(minutes=5)
            db.flush()
            enqueue_workflow_execution(
                execution_id=str(execution.id),
                workflow_id=str(wf.id),
                workspace_id=str(sched.workspace_id),
            )
            dispatched += 1
        db.commit()
    return {"dispatched": dispatched}
