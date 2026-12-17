"""Automation Scheduler endpoints supporting cron validation, toggling, and manual triggers."""

import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, get_workspace_context, require_workspace_roles
from app.core.config import Settings, get_settings
from app.core.security import redact_secrets
from app.db.models import Execution, Schedule, Workflow
from app.db.session import get_db
from app.schemas.common import ExecutionOut, ScheduleOut
from app.services.workspace_service import record_audit_log
from app.workflows.executor import execute_workflow_definition

router = APIRouter(prefix="/schedules", tags=["Automation Scheduler"])

CRON_FIELD_RE = re.compile(r"^(\*|\d+|\*/\d+|\d+-\d+|\d+(,\d+)+)$")


def validate_cron_expression(expr: str) -> list[str]:
    parts = expr.strip().split()
    if len(parts) != 5:
        raise ValueError("Cron expression must have exactly 5 fields (minute hour day month weekday)")
    for part in parts:
        if not CRON_FIELD_RE.match(part):
            raise ValueError(f"Invalid cron token '{part}'")
    return parts


class ScheduleCreateRequest(BaseModel):
    workflow_id: uuid.UUID
    name: str = Field(min_length=2, max_length=160)
    cron_expression: str = Field(min_length=9, max_length=64)
    timezone: str = Field(default="UTC", max_length=64)
    is_enabled: bool = True
    input_payload: dict[str, Any] = Field(default_factory=dict)


class ScheduleUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    cron_expression: str | None = Field(default=None, min_length=9, max_length=64)
    is_enabled: bool | None = None


@router.get("", response_model=list[ScheduleOut])
def list_schedules(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[ScheduleOut]:
    rows = (
        db.query(Schedule)
        .filter(Schedule.workspace_id == ctx.workspace.id)
        .order_by(Schedule.created_at.desc())
        .all()
    )
    return [ScheduleOut.model_validate(s) for s in rows]


@router.post("", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
def create_schedule(
    payload: ScheduleCreateRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> ScheduleOut:
    try:
        validate_cron_expression(payload.cron_expression)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    wf = (
        db.query(Workflow)
        .filter(Workflow.id == payload.workflow_id, Workflow.workspace_id == ctx.workspace.id)
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")

    schedule = Schedule(
        workspace_id=ctx.workspace.id,
        workflow_id=wf.id,
        name=payload.name.strip(),
        cron_expression=payload.cron_expression.strip(),
        timezone=payload.timezone.strip(),
        is_enabled=payload.is_enabled,
        input_payload=redact_secrets(payload.input_payload),
        next_run_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    db.add(schedule)
    db.flush()
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="schedule.created",
        resource_type="schedule",
        resource_id=str(schedule.id),
        details={"name": schedule.name, "cron": schedule.cron_expression},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(schedule)
    return ScheduleOut.model_validate(schedule)


@router.patch("/{schedule_id}", response_model=ScheduleOut)
def update_schedule(
    schedule_id: uuid.UUID,
    payload: ScheduleUpdateRequest,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> ScheduleOut:
    schedule = (
        db.query(Schedule)
        .filter(Schedule.id == schedule_id, Schedule.workspace_id == ctx.workspace.id)
        .first()
    )
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")

    if payload.name is not None:
        schedule.name = payload.name.strip()
    if payload.cron_expression is not None:
        try:
            validate_cron_expression(payload.cron_expression)
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc
        schedule.cron_expression = payload.cron_expression.strip()
    if payload.is_enabled is not None:
        schedule.is_enabled = payload.is_enabled

    db.commit()
    db.refresh(schedule)
    return ScheduleOut.model_validate(schedule)


@router.post("/{schedule_id}/trigger", response_model=ExecutionOut)
async def trigger_schedule_now(
    schedule_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ExecutionOut:
    schedule = (
        db.query(Schedule)
        .filter(Schedule.id == schedule_id, Schedule.workspace_id == ctx.workspace.id)
        .first()
    )
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")

    wf = db.query(Workflow).filter(Workflow.id == schedule.workflow_id).first()
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Linked workflow not found")

    now = datetime.now(timezone.utc)
    execution = Execution(
        workspace_id=ctx.workspace.id,
        workflow_id=wf.id,
        triggered_by=ctx.user.id,
        status="pending",
        trigger_type="schedule",
        input_payload=schedule.input_payload,
        current_step=f"schedule:{schedule.name}",
    )
    db.add(execution)
    schedule.last_run_at = now
    schedule.next_run_at = now + timedelta(minutes=5)
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="schedule.triggered",
        resource_type="schedule",
        resource_id=str(schedule.id),
        details={"execution_id": str(execution.id)},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(execution)

    result = await execute_workflow_definition(
        db,
        execution=execution,
        workflow=wf,
        workspace=ctx.workspace,
        actor_user_id=ctx.user.id,
        settings=settings,
    )
    return ExecutionOut.model_validate(result)


@router.delete("/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_schedule(
    schedule_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> None:
    schedule = (
        db.query(Schedule)
        .filter(Schedule.id == schedule_id, Schedule.workspace_id == ctx.workspace.id)
        .first()
    )
    if schedule is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Schedule not found")
    db.delete(schedule)
    db.commit()
