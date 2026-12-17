"""Workspace-scoped resource endpoints powering Phase 1 dashboard and management pages."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, get_workspace_context, require_workspace_roles
from app.db.models import (
    Agent,
    Approval,
    AuditLog,
    Execution,
    MCPServer,
    Memory,
    Schedule,
    Trace,
    Workflow,
)
from app.db.session import get_db
from app.schemas.common import (
    AgentCreate,
    AgentOut,
    AgentUpdate,
    ApprovalOut,
    AuditLogOut,
    ExecutionOut,
    MemoryOut,
    OverviewKPIs,
    ScheduleOut,
    TraceOut,
    WorkflowCreate,
    WorkflowOut,
)
from app.services.workspace_service import record_audit_log, slugify

router = APIRouter(tags=["Workspace Resources"])


@router.get("/dashboard/overview", response_model=OverviewKPIs)
def get_dashboard_overview(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> OverviewKPIs:
    wid = ctx.workspace.id
    total_agents = db.query(func.count(Agent.id)).filter(Agent.workspace_id == wid).scalar() or 0
    enabled_agents = (
        db.query(func.count(Agent.id)).filter(Agent.workspace_id == wid, Agent.is_enabled.is_(True)).scalar() or 0
    )
    total_workflows = db.query(func.count(Workflow.id)).filter(Workflow.workspace_id == wid).scalar() or 0
    connected_mcp = (
        db.query(func.count(MCPServer.id))
        .filter(MCPServer.workspace_id == wid, MCPServer.status == "connected")
        .scalar()
        or 0
    )
    total_executions = db.query(func.count(Execution.id)).filter(Execution.workspace_id == wid).scalar() or 0
    running_executions = (
        db.query(func.count(Execution.id))
        .filter(Execution.workspace_id == wid, Execution.status.in_(["running", "pending"]))
        .scalar()
        or 0
    )
    pending_approvals = (
        db.query(func.count(Approval.id))
        .filter(Approval.workspace_id == wid, Approval.status == "pending")
        .scalar()
        or 0
    )
    total_tokens = (
        db.query(func.coalesce(func.sum(Execution.total_tokens), 0))
        .filter(Execution.workspace_id == wid)
        .scalar()
        or 0
    )

    recent_executions = (
        db.query(Execution)
        .filter(Execution.workspace_id == wid)
        .order_by(Execution.created_at.desc())
        .limit(8)
        .all()
    )
    recent_audit = (
        db.query(AuditLog)
        .filter(AuditLog.workspace_id == wid)
        .order_by(AuditLog.created_at.desc())
        .limit(8)
        .all()
    )

    return OverviewKPIs(
        total_agents=total_agents,
        enabled_agents=enabled_agents,
        total_workflows=total_workflows,
        connected_mcp_servers=connected_mcp,
        total_executions=total_executions,
        running_executions=running_executions,
        pending_approvals=pending_approvals,
        total_tokens_consumed=int(total_tokens),
        recent_executions=[ExecutionOut.model_validate(e) for e in recent_executions],
        recent_audit_logs=[AuditLogOut.model_validate(a) for a in recent_audit],
        daily_activity=[],
    )


@router.get("/agents", response_model=list[AgentOut])
def list_agents(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[AgentOut]:
    agents = (
        db.query(Agent)
        .filter(Agent.workspace_id == ctx.workspace.id)
        .order_by(Agent.created_at.asc())
        .all()
    )
    return [AgentOut.model_validate(a) for a in agents]


@router.post("/agents", response_model=AgentOut, status_code=status.HTTP_201_CREATED)
def create_agent(
    payload: AgentCreate,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> AgentOut:
    base_slug = slugify(payload.name)
    candidate = base_slug
    if db.query(Agent).filter(Agent.workspace_id == ctx.workspace.id, Agent.slug == candidate).first():
        candidate = f"{base_slug}-{uuid.uuid4().hex[:5]}"

    agent = Agent(
        workspace_id=ctx.workspace.id,
        name=payload.name.strip(),
        slug=candidate,
        agent_type=payload.agent_type.strip(),
        description=payload.description,
        system_prompt=payload.system_prompt,
        model_provider=payload.model_provider,
        model_name=payload.model_name,
        temperature=payload.temperature,
        max_steps=payload.max_steps,
        is_enabled=payload.is_enabled,
        allowed_tools=payload.allowed_tools,
    )
    db.add(agent)
    db.flush()
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="agent.created",
        resource_type="agent",
        resource_id=str(agent.id),
        details={"name": agent.name, "agent_type": agent.agent_type},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(agent)
    return AgentOut.model_validate(agent)


@router.patch("/agents/{agent_id}", response_model=AgentOut)
def update_agent(
    agent_id: uuid.UUID,
    payload: AgentUpdate,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> AgentOut:
    agent = (
        db.query(Agent)
        .filter(Agent.id == agent_id, Agent.workspace_id == ctx.workspace.id)
        .first()
    )
    if agent is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agent not found")

    updates = payload.model_dump(exclude_none=True)
    for field, value in updates.items():
        setattr(agent, field, value)

    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="agent.updated",
        resource_type="agent",
        resource_id=str(agent.id),
        details={"updated_fields": list(updates.keys())},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(agent)
    return AgentOut.model_validate(agent)


@router.get("/executions", response_model=list[ExecutionOut])
def list_executions(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[ExecutionOut]:
    rows = (
        db.query(Execution)
        .filter(Execution.workspace_id == ctx.workspace.id)
        .order_by(Execution.created_at.desc())
        .limit(50)
        .all()
    )
    return [ExecutionOut.model_validate(e) for e in rows]


@router.get("/audit-logs", response_model=list[AuditLogOut])
def list_audit_logs(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[AuditLogOut]:
    rows = (
        db.query(AuditLog)
        .filter(AuditLog.workspace_id == ctx.workspace.id)
        .order_by(AuditLog.created_at.desc())
        .limit(100)
        .all()
    )
    return [AuditLogOut.model_validate(a) for a in rows]
