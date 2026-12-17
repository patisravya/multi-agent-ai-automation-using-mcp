"""Human-in-the-loop Approval Center endpoints with expiration check and execution resumption."""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.agents.graph import run_multi_agent_orchestration
from app.api.deps import WorkspaceContext, get_workspace_context, require_workspace_roles
from app.core.config import Settings, get_settings
from app.db.models import Approval, Execution, Workflow
from app.db.session import get_db
from app.schemas.common import ApprovalOut
from app.services.workspace_service import record_audit_log
from app.workflows.executor import execute_workflow_definition

router = APIRouter(prefix="/approvals", tags=["Approvals"])


class ApprovalDecisionRequest(BaseModel):
    decision_note: str | None = None


@router.get("", response_model=list[ApprovalOut])
def list_approvals(
    status_filter: str | None = None,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[ApprovalOut]:
    query = db.query(Approval).filter(Approval.workspace_id == ctx.workspace.id)
    if status_filter:
        query = query.filter(Approval.status == status_filter)
    rows = query.order_by(Approval.created_at.desc()).limit(100).all()
    return [ApprovalOut.model_validate(a) for a in rows]


@router.post("/{approval_id}/approve")
async def approve_request(
    approval_id: uuid.UUID,
    payload: ApprovalDecisionRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    approval = (
        db.query(Approval)
        .filter(Approval.id == approval_id, Approval.workspace_id == ctx.workspace.id)
        .first()
    )
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval is already '{approval.status}'",
        )

    now = datetime.now(timezone.utc)
    if approval.expires_at is not None:
        expires = (
            approval.expires_at.replace(tzinfo=timezone.utc)
            if approval.expires_at.tzinfo is None
            else approval.expires_at
        )
        if expires < now:
            approval.status = "expired"
            db.commit()
            raise HTTPException(status_code=status.HTTP_410_GONE, detail="Approval request has expired")

    approval.status = "approved"
    approval.decided_by = ctx.user.id
    approval.decision_note = payload.decision_note
    approval.decided_at = now

    ip = request.client.host if request.client else None
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="approval.approved",
        resource_type="approval",
        resource_id=str(approval.id),
        details={
            "execution_id": str(approval.execution_id),
            "classification": approval.policy_classification,
            "note": payload.decision_note,
        },
        ip_address=ip,
    )
    db.commit()

    # Resume execution cleanly
    execution = (
        db.query(Execution)
        .filter(Execution.id == approval.execution_id, Execution.workspace_id == ctx.workspace.id)
        .first()
    )
    resumed_status = "approved"
    if execution is not None and execution.workflow_id is not None:
        wf = db.query(Workflow).filter(Workflow.id == execution.workflow_id).first()
        if wf is not None:
            perms = approval.requested_permissions or {}
            node_id = perms.get("node_id")
            tool_name = perms.get("tool_name")
            resumed = await execute_workflow_definition(
                db,
                execution=execution,
                workflow=wf,
                workspace=ctx.workspace,
                actor_user_id=ctx.user.id,
                pre_approved_nodes={str(node_id)} if node_id else set(),
                pre_approved_tools={str(tool_name)} if tool_name else set(),
                settings=settings,
            )
            resumed_status = resumed.status
    elif execution is not None and execution.trigger_type == "playground":
        perms = approval.requested_permissions or {}
        tool_name = perms.get("tool_name")
        orig_prompt = str((execution.input_payload or {}).get("prompt") or "Resume approved action")
        orch_res = await run_multi_agent_orchestration(
            db,
            workspace=ctx.workspace,
            user=ctx.user,
            prompt=orig_prompt,
            pre_approved_tools=[str(tool_name)] if tool_name else [],
            ip_address=ip,
            settings=settings,
        )
        execution.status = "resumed"
        db.commit()
        resumed_status = orch_res["status"]

    db.refresh(approval)
    return {
        "approval": ApprovalOut.model_validate(approval),
        "resumed_execution_status": resumed_status,
    }


@router.post("/{approval_id}/reject", response_model=ApprovalOut)
def reject_request(
    approval_id: uuid.UUID,
    payload: ApprovalDecisionRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> ApprovalOut:
    approval = (
        db.query(Approval)
        .filter(Approval.id == approval_id, Approval.workspace_id == ctx.workspace.id)
        .first()
    )
    if approval is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Approval request not found")
    if approval.status != "pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval is already '{approval.status}'",
        )

    now = datetime.now(timezone.utc)
    approval.status = "rejected"
    approval.decided_by = ctx.user.id
    approval.decision_note = payload.decision_note
    approval.decided_at = now

    execution = db.query(Execution).filter(Execution.id == approval.execution_id).first()
    if execution is not None and execution.status == "awaiting_approval":
        execution.status = "cancelled"
        execution.error_message = f"Rejected by human reviewer: {payload.decision_note or 'No note'}"
        execution.completed_at = now

    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="approval.rejected",
        resource_type="approval",
        resource_id=str(approval.id),
        details={"execution_id": str(approval.execution_id), "note": payload.decision_note},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(approval)
    return ApprovalOut.model_validate(approval)
