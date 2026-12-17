"""Workflow execution trigger and cancellation endpoints."""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, require_workspace_roles
from app.core.config import Settings, get_settings
from app.core.security import redact_secrets
from app.db.models import Execution, Workflow
from app.db.session import get_db
from app.schemas.common import ExecutionOut
from app.services.workspace_service import record_audit_log
from app.workflows.executor import execute_workflow_definition

router = APIRouter(tags=["Execution Engine"])


class WorkflowExecuteRequest(BaseModel):
    input_payload: dict[str, Any] = Field(default_factory=dict)
    async_mode: bool = False
    force_mock: bool = False


@router.post("/workflows/{workflow_id}/execute", response_model=ExecutionOut)
async def execute_workflow_endpoint(
    workflow_id: uuid.UUID,
    payload: WorkflowExecuteRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExecutionOut:
    wf = (
        db.query(Workflow)
        .filter(Workflow.id == workflow_id, Workflow.workspace_id == ctx.workspace.id)
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")

    execution = Execution(
        workspace_id=ctx.workspace.id,
        workflow_id=wf.id,
        triggered_by=ctx.user.id,
        status="pending",
        trigger_type="workflow_manual",
        input_payload=redact_secrets(payload.input_payload),
        current_step="queued",
    )
    db.add(execution)
    db.flush()

    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="workflow.execution_started",
        resource_type="execution",
        resource_id=str(execution.id),
        details={"workflow_id": str(wf.id), "async_mode": payload.async_mode},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(execution)

    if payload.async_mode:
        from app.workers.tasks import enqueue_workflow_execution

        celery_id = enqueue_workflow_execution(
            execution_id=str(execution.id),
            workflow_id=str(wf.id),
            workspace_id=str(ctx.workspace.id),
            user_id=str(ctx.user.id),
            force_mock=payload.force_mock,
        )
        execution.celery_task_id = celery_id
        db.commit()
        db.refresh(execution)
        return ExecutionOut.model_validate(execution)

    result = await execute_workflow_definition(
        db,
        execution=execution,
        workflow=wf,
        workspace=ctx.workspace,
        actor_user_id=ctx.user.id,
        force_mock=payload.force_mock,
        settings=settings,
    )
    return ExecutionOut.model_validate(result)


@router.post("/executions/{execution_id}/cancel", response_model=ExecutionOut)
def cancel_execution(
    execution_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> ExecutionOut:
    execution = (
        db.query(Execution)
        .filter(Execution.id == execution_id, Execution.workspace_id == ctx.workspace.id)
        .first()
    )
    if execution is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Execution not found")

    if execution.status in ("completed", "failed", "cancelled"):
        return ExecutionOut.model_validate(execution)

    if execution.celery_task_id:
        try:
            from app.workers.celery_app import celery_app

            celery_app.control.revoke(execution.celery_task_id, terminate=True)
        except Exception:
            pass

    execution.status = "cancelled"
    execution.current_step = "cancelled_by_user"
    execution.completed_at = datetime.now(timezone.utc)
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="execution.cancelled",
        resource_type="execution",
        resource_id=str(execution.id),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(execution)
    return ExecutionOut.model_validate(execution)
