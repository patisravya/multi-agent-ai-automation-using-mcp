"""Phase 4 Workflow CRUD, Validation, Versioning, and NL Generation endpoints."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, get_workspace_context, require_workspace_roles
from app.core.config import Settings, get_settings
from app.db.models import MCPServer, MCPTool, Workflow, WorkflowNode
from app.db.session import get_db
from app.schemas.common import WorkflowOut
from app.services.workspace_service import record_audit_log
from app.workflows.nl_generator import generate_workflow_from_prompt
from app.workflows.schema import (
    WorkflowValidationResult,
    normalize_definition,
    validate_workflow_dag,
)

router = APIRouter(prefix="/workflows", tags=["Workflows"])


class WorkflowCreatePayload(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = ""
    source_prompt: str | None = None
    status: str = Field(default="draft", pattern="^(draft|active|archived)$")
    definition: dict[str, Any] = Field(default_factory=lambda: {"nodes": [], "edges": []})


class WorkflowUpdatePayload(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = None
    status: str | None = Field(default=None, pattern="^(draft|active|archived)$")
    definition: dict[str, Any] | None = None


class WorkflowGenerateRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=4000)
    name: str | None = None
    save: bool = False
    force_mock: bool = False


def _sync_workflow_nodes(db: Session, workflow: Workflow, definition_dict: dict[str, Any]) -> None:
    db.query(WorkflowNode).filter(WorkflowNode.workflow_id == workflow.id).delete()
    norm = normalize_definition(definition_dict)
    for node in norm.nodes:
        db.add(
            WorkflowNode(
                workspace_id=workflow.workspace_id,
                workflow_id=workflow.id,
                node_key=node.id,
                node_type=node.node_type,
                label=node.label,
                position=node.position.model_dump(),
                config={**node.config, "retry_config": node.retry_config.model_dump()},
            )
        )


@router.get("", response_model=list[WorkflowOut])
def list_workflows(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[WorkflowOut]:
    rows = (
        db.query(Workflow)
        .filter(Workflow.workspace_id == ctx.workspace.id)
        .order_by(Workflow.updated_at.desc())
        .all()
    )
    return [WorkflowOut.model_validate(w) for w in rows]


@router.post("/validate", response_model=WorkflowValidationResult)
def validate_workflow_endpoint(
    payload: dict[str, Any],
    ctx: WorkspaceContext = Depends(get_workspace_context),
) -> WorkflowValidationResult:
    _ = ctx
    norm = normalize_definition(payload)
    return validate_workflow_dag(norm)


@router.post("/generate")
async def generate_workflow_endpoint(
    payload: WorkflowGenerateRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    servers = db.query(MCPServer).filter(MCPServer.workspace_id == ctx.workspace.id).all()
    srv_names = {s.id: s.name for s in servers}
    tools = (
        db.query(MCPTool)
        .filter(MCPTool.workspace_id == ctx.workspace.id, MCPTool.is_enabled.is_(True))
        .all()
    )
    available_tools = [
        {
            "server_name": srv_names.get(t.server_id, "unknown"),
            "name": t.name,
            "description": t.description,
            "risk_level": t.risk_level,
        }
        for t in tools
    ]

    try:
        definition, validation, is_mock = await generate_workflow_from_prompt(
            prompt=payload.prompt,
            available_tools=available_tools,
            force_mock=payload.force_mock,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    saved_wf: WorkflowOut | None = None
    if payload.save:
        wf = Workflow(
            workspace_id=ctx.workspace.id,
            created_by=ctx.user.id,
            name=(payload.name or payload.prompt[:56]).strip(),
            description="Generated from natural language prompt",
            source_prompt=payload.prompt,
            version=1,
            status="draft",
            definition=definition.model_dump(),
        )
        db.add(wf)
        db.flush()
        _sync_workflow_nodes(db, wf, wf.definition)
        record_audit_log(
            db,
            workspace_id=ctx.workspace.id,
            actor_user_id=ctx.user.id,
            action="workflow.generated",
            resource_type="workflow",
            resource_id=str(wf.id),
            details={"name": wf.name, "node_count": len(definition.nodes)},
            ip_address=request.client.host if request.client else None,
        )
        db.commit()
        db.refresh(wf)
        saved_wf = WorkflowOut.model_validate(wf)

    return {
        "definition": definition.model_dump(),
        "validation": validation.model_dump(),
        "is_mock": is_mock,
        "workflow": saved_wf.model_dump() if saved_wf else None,
    }


@router.post("", response_model=WorkflowOut, status_code=status.HTTP_201_CREATED)
def create_workflow(
    payload: WorkflowCreatePayload,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> WorkflowOut:
    norm = normalize_definition(payload.definition)
    if norm.nodes:
        val = validate_workflow_dag(norm)
        if not val.valid:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="; ".join(val.errors))

    wf = Workflow(
        workspace_id=ctx.workspace.id,
        created_by=ctx.user.id,
        name=payload.name.strip(),
        description=payload.description,
        source_prompt=payload.source_prompt,
        definition=norm.model_dump(),
        status=payload.status,
        version=1,
    )
    db.add(wf)
    db.flush()
    _sync_workflow_nodes(db, wf, wf.definition)
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="workflow.created",
        resource_type="workflow",
        resource_id=str(wf.id),
        details={"name": wf.name, "version": wf.version},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(wf)
    return WorkflowOut.model_validate(wf)


@router.get("/{workflow_id}", response_model=WorkflowOut)
def get_workflow(
    workflow_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> WorkflowOut:
    wf = (
        db.query(Workflow)
        .filter(Workflow.id == workflow_id, Workflow.workspace_id == ctx.workspace.id)
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
    return WorkflowOut.model_validate(wf)


@router.put("/{workflow_id}", response_model=WorkflowOut)
def update_workflow(
    workflow_id: uuid.UUID,
    payload: WorkflowUpdatePayload,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> WorkflowOut:
    wf = (
        db.query(Workflow)
        .filter(Workflow.id == workflow_id, Workflow.workspace_id == ctx.workspace.id)
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")

    if payload.name is not None:
        wf.name = payload.name.strip()
    if payload.description is not None:
        wf.description = payload.description
    if payload.status is not None:
        wf.status = payload.status
    if payload.definition is not None:
        norm = normalize_definition(payload.definition)
        val = validate_workflow_dag(norm)
        if not val.valid:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="; ".join(val.errors))
        wf.definition = norm.model_dump()
        wf.version += 1
        _sync_workflow_nodes(db, wf, wf.definition)

    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="workflow.updated",
        resource_type="workflow",
        resource_id=str(wf.id),
        details={"version": wf.version, "status": wf.status},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(wf)
    return WorkflowOut.model_validate(wf)


@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_workflow(
    workflow_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    wf = (
        db.query(Workflow)
        .filter(Workflow.id == workflow_id, Workflow.workspace_id == ctx.workspace.id)
        .first()
    )
    if wf is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workflow not found")
    db.delete(wf)
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="workflow.deleted",
        resource_type="workflow",
        resource_id=str(workflow_id),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
