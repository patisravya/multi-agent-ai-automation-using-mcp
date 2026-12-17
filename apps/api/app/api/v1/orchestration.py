"""Orchestration and detailed execution inspection endpoints."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agents.graph import run_multi_agent_orchestration
from app.api.deps import WorkspaceContext, get_workspace_context, require_workspace_roles
from app.core.config import Settings, get_settings
from app.db.models import Approval, Execution, Task, ToolCall, Trace
from app.db.session import get_db

router = APIRouter(tags=["Orchestration"])


class OrchestrationRunRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    pre_approved_tools: list[str] = Field(default_factory=list)
    force_mock: bool = False


@router.post("/orchestration/run")
async def run_orchestration(
    payload: OrchestrationRunRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    return await run_multi_agent_orchestration(
        db,
        workspace=ctx.workspace,
        user=ctx.user,
        prompt=payload.prompt,
        pre_approved_tools=payload.pre_approved_tools,
        force_mock=payload.force_mock,
        ip_address=request.client.host if request.client else None,
        settings=settings,
    )


@router.get("/executions/{execution_id}")
def get_execution_detail(
    execution_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    ex = (
        db.query(Execution)
        .filter(Execution.id == execution_id, Execution.workspace_id == ctx.workspace.id)
        .first()
    )
    if ex is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Execution not found")

    tasks = db.query(Task).filter(Task.execution_id == ex.id).order_by(Task.created_at.asc()).all()
    tool_calls = db.query(ToolCall).filter(ToolCall.execution_id == ex.id).order_by(ToolCall.created_at.asc()).all()
    approvals = db.query(Approval).filter(Approval.execution_id == ex.id).order_by(Approval.created_at.asc()).all()
    traces = db.query(Trace).filter(Trace.execution_id == ex.id).order_by(Trace.created_at.asc()).all()

    return {
        "execution": {
            "id": str(ex.id),
            "workspace_id": str(ex.workspace_id),
            "workflow_id": str(ex.workflow_id) if ex.workflow_id else None,
            "status": ex.status,
            "trigger_type": ex.trigger_type,
            "current_step": ex.current_step,
            "total_tokens": ex.total_tokens,
            "duration_ms": ex.duration_ms,
            "input_payload": ex.input_payload,
            "output_payload": ex.output_payload,
            "error_message": ex.error_message,
            "created_at": ex.created_at,
            "completed_at": ex.completed_at,
        },
        "tasks": [
            {
                "id": str(t.id),
                "title": t.title,
                "status": t.status,
                "retry_count": t.retry_count,
                "output_data": t.output_data,
            }
            for t in tasks
        ],
        "tool_calls": [
            {
                "id": str(tc.id),
                "server_name": tc.server_name,
                "tool_name": tc.tool_name,
                "status": tc.status,
                "duration_ms": tc.duration_ms,
                "arguments": tc.arguments,
                "result": tc.result,
                "error_message": tc.error_message,
            }
            for tc in tool_calls
        ],
        "approvals": [
            {
                "id": str(ap.id),
                "policy_classification": ap.policy_classification,
                "action_description": ap.action_description,
                "status": ap.status,
                "requested_permissions": ap.requested_permissions,
            }
            for ap in approvals
        ],
        "traces": [
            {
                "id": str(tr.id),
                "trace_id": tr.trace_id,
                "span_id": tr.span_id,
                "span_name": tr.span_name,
                "agent_name": tr.agent_name,
                "model_provider": tr.model_provider,
                "token_count": tr.token_count,
                "duration_ms": tr.duration_ms,
                "status": tr.status,
            }
            for tr in traces
        ],
    }
