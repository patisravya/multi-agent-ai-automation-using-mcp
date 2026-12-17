"""Phase 2 MCP Integration Hub, Discovery, Health Check, and Tool Execution endpoints."""

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, get_workspace_context, require_workspace_roles
from app.core.config import Settings, get_settings
from app.core.security import CredentialCipher
from app.db.models import MCPServer, MCPTool
from app.db.session import get_db
from app.mcp_core.client_manager import MCPClientManager
from app.mcp_core.registry import build_preset_server_config
from app.mcp_core.security import validate_mcp_transport_target
from app.schemas.common import MarketplaceEntry
from app.schemas.mcp import (
    MCPDiscoveryResponse,
    MCPHealthResponse,
    MCPPresetConnectRequest,
    MCPServerCreate,
    MCPServerDetailOut,
    MCPToolExecuteRequest,
    MCPToolExecuteResponse,
    MCPToolOut,
)
from app.services.mcp_service import (
    build_spec_from_server,
    discover_and_sync_server,
    execute_mcp_tool_recorded,
)
from app.services.workspace_service import record_audit_log

router = APIRouter(prefix="/mcp", tags=["MCP Integration Hub"])

MARKETPLACE_CATALOG: list[MarketplaceEntry] = [
    MarketplaceEntry(
        id="agentflow-mcp",
        name="AgentFlow Built-in MCP Server",
        provider="agentflow",
        category="Orchestration",
        transport="stdio / streamable_http",
        description="Official AgentFlow MCP server exposing workflow creation, execution, status, pause, and reporting tools.",
        auth_required=False,
        phase_status="Ready",
        tools_preview=[
            "create_workflow",
            "list_workflows",
            "execute_workflow",
            "get_execution_status",
            "pause_execution",
            "get_execution_report",
        ],
    ),
    MarketplaceEntry(
        id="github-mcp",
        name="GitHub MCP",
        provider="github",
        category="Developer Tools",
        transport="stdio",
        description="Inspect repositories, pull requests, issues, and code search via genuine MCP protocol (supports live PAT or labeled dev mock mode).",
        auth_required=True,
        phase_status="Ready",
        tools_preview=["list_repositories", "get_issue", "list_pull_requests", "search_code", "create_issue"],
    ),
    MarketplaceEntry(
        id="gmail-mcp",
        name="Gmail MCP",
        provider="google_gmail",
        category="Communication",
        transport="stdio",
        description="Search threads, read messages, and draft or send emails with CONTROLLED_WRITE approval gates.",
        auth_required=True,
        phase_status="Ready",
        tools_preview=["search_messages", "read_thread", "create_draft", "send_message"],
    ),
    MarketplaceEntry(
        id="gcalendar-mcp",
        name="Google Calendar MCP",
        provider="google_calendar",
        category="Scheduling",
        transport="stdio",
        description="Query availability, list upcoming events, and create calendar invitations safely.",
        auth_required=True,
        phase_status="Ready",
        tools_preview=["list_events", "find_free_slots", "create_event"],
    ),
]


def _serialize_server(db: Session, srv: MCPServer) -> MCPServerDetailOut:
    tool_count = db.query(func.count(MCPTool.id)).filter(MCPTool.server_id == srv.id).scalar() or 0
    out = MCPServerDetailOut.model_validate(srv)
    out.tool_count = int(tool_count)
    out.has_credentials = bool(srv.encrypted_credentials)
    return out


def _get_workspace_server(db: Session, workspace_id: uuid.UUID, server_id: uuid.UUID) -> MCPServer:
    srv = (
        db.query(MCPServer)
        .filter(MCPServer.id == server_id, MCPServer.workspace_id == workspace_id)
        .first()
    )
    if srv is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="MCP server not found")
    return srv


@router.get("/marketplace", response_model=list[MarketplaceEntry])
def get_marketplace(ctx: WorkspaceContext = Depends(get_workspace_context)) -> list[MarketplaceEntry]:
    _ = ctx
    return MARKETPLACE_CATALOG


@router.get("/servers", response_model=list[MCPServerDetailOut])
def list_mcp_servers(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[MCPServerDetailOut]:
    servers = (
        db.query(MCPServer)
        .filter(MCPServer.workspace_id == ctx.workspace.id)
        .order_by(MCPServer.created_at.desc())
        .all()
    )
    return [_serialize_server(db, s) for s in servers]


@router.post("/servers", response_model=MCPDiscoveryResponse, status_code=status.HTTP_201_CREATED)
async def register_mcp_server(
    payload: MCPServerCreate,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MCPDiscoveryResponse:
    try:
        validate_mcp_transport_target(payload.transport, payload.endpoint_or_command, payload.args)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    existing = (
        db.query(MCPServer)
        .filter(MCPServer.workspace_id == ctx.workspace.id, MCPServer.name == payload.name.strip())
        .first()
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An MCP server with this name already exists")

    cipher = CredentialCipher(settings)
    encrypted_creds = cipher.encrypt_dict(payload.credentials) if payload.credentials else None

    server = MCPServer(
        workspace_id=ctx.workspace.id,
        name=payload.name.strip(),
        provider=payload.provider.strip(),
        transport=payload.transport,
        endpoint_or_command=payload.endpoint_or_command.strip(),
        args=payload.args,
        status="registered",
        config={"env_vars": payload.env_vars, "headers": payload.headers},
        encrypted_credentials=encrypted_creds,
        is_mock=payload.is_mock,
    )
    db.add(server)
    db.flush()

    ip = request.client.host if request.client else None
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="mcp.server_registered",
        resource_type="mcp_server",
        resource_id=str(server.id),
        details={"name": server.name, "transport": server.transport, "is_mock": server.is_mock},
        ip_address=ip,
    )
    db.commit()
    db.refresh(server)

    if payload.auto_discover:
        try:
            discovery, tools = await discover_and_sync_server(
                db,
                server,
                actor_user_id=ctx.user.id,
                ip_address=ip,
                settings=settings,
            )
            return MCPDiscoveryResponse(
                server=_serialize_server(db, server),
                tools=[MCPToolOut.model_validate(t) for t in tools],
                resources=discovery.resources,
                prompts=discovery.prompts,
            )
        except Exception:
            # Keep server registered in 'error' status so user can inspect error and retry
            db.refresh(server)

    return MCPDiscoveryResponse(
        server=_serialize_server(db, server),
        tools=[],
        resources=[],
        prompts=[],
    )


@router.post("/servers/connect-preset", response_model=MCPDiscoveryResponse, status_code=status.HTTP_201_CREATED)
async def connect_preset_server(
    payload: MCPPresetConnectRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MCPDiscoveryResponse:
    try:
        preset = build_preset_server_config(
            payload.preset_id,
            workspace_id=str(ctx.workspace.id),
            database_url=settings.DATABASE_URL,
            credentials=payload.credentials,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    server_name = (payload.name or preset["name"]).strip()
    existing = (
        db.query(MCPServer)
        .filter(MCPServer.workspace_id == ctx.workspace.id, MCPServer.name == server_name)
        .first()
    )
    if existing is not None:
        server_name = f"{server_name} ({uuid.uuid4().hex[:4]})"

    cipher = CredentialCipher(settings)
    encrypted_creds = cipher.encrypt_dict(preset["credentials"]) if preset["credentials"] else None

    server = MCPServer(
        workspace_id=ctx.workspace.id,
        name=server_name,
        provider=preset["provider"],
        transport=preset["transport"],
        endpoint_or_command=preset["endpoint_or_command"],
        args=preset["args"],
        status="registered",
        config=preset["config"],
        encrypted_credentials=encrypted_creds,
        is_mock=preset["is_mock"],
    )
    db.add(server)
    db.flush()

    ip = request.client.host if request.client else None
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="mcp.preset_connected",
        resource_type="mcp_server",
        resource_id=str(server.id),
        details={"preset_id": payload.preset_id, "is_mock": server.is_mock},
        ip_address=ip,
    )
    db.commit()
    db.refresh(server)

    if payload.auto_discover:
        discovery, tools = await discover_and_sync_server(
            db,
            server,
            actor_user_id=ctx.user.id,
            ip_address=ip,
            settings=settings,
        )
        return MCPDiscoveryResponse(
            server=_serialize_server(db, server),
            tools=[MCPToolOut.model_validate(t) for t in tools],
            resources=discovery.resources,
            prompts=discovery.prompts,
        )

    return MCPDiscoveryResponse(server=_serialize_server(db, server), tools=[], resources=[], prompts=[])


@router.post("/servers/{server_id}/discover", response_model=MCPDiscoveryResponse)
async def discover_server(
    server_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MCPDiscoveryResponse:
    server = _get_workspace_server(db, ctx.workspace.id, server_id)
    ip = request.client.host if request.client else None
    try:
        discovery, tools = await discover_and_sync_server(
            db,
            server,
            actor_user_id=ctx.user.id,
            ip_address=ip,
            settings=settings,
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"MCP discovery failed: {exc}",
        ) from exc

    return MCPDiscoveryResponse(
        server=_serialize_server(db, server),
        tools=[MCPToolOut.model_validate(t) for t in tools],
        resources=discovery.resources,
        prompts=discovery.prompts,
    )


@router.post("/servers/{server_id}/health", response_model=MCPHealthResponse)
async def check_server_health(
    server_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MCPHealthResponse:
    server = _get_workspace_server(db, ctx.workspace.id, server_id)
    spec = build_spec_from_server(server, settings=settings)
    health = await MCPClientManager().health_check(spec)

    server.status = "connected" if health.healthy else "error"
    server.last_health_check_at = datetime.now(timezone.utc)
    server.last_error = health.error
    if health.protocol_version:
        server.protocol_version = health.protocol_version
    db.commit()

    return MCPHealthResponse(
        server_id=server.id,
        status=server.status,
        healthy=health.healthy,
        latency_ms=health.latency_ms,
        protocol_version=health.protocol_version,
        error=health.error,
    )


@router.get("/servers/{server_id}/tools", response_model=list[MCPToolOut])
def list_server_tools(
    server_id: uuid.UUID,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[MCPToolOut]:
    server = _get_workspace_server(db, ctx.workspace.id, server_id)
    tools = (
        db.query(MCPTool)
        .filter(MCPTool.server_id == server.id, MCPTool.workspace_id == ctx.workspace.id)
        .order_by(MCPTool.name.asc())
        .all()
    )
    return [MCPToolOut.model_validate(t) for t in tools]


@router.post("/servers/{server_id}/tools/{tool_name}/execute", response_model=MCPToolExecuteResponse)
async def execute_server_tool(
    server_id: uuid.UUID,
    tool_name: str,
    payload: MCPToolExecuteRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MCPToolExecuteResponse:
    server = _get_workspace_server(db, ctx.workspace.id, server_id)
    tool = (
        db.query(MCPTool)
        .filter(
            MCPTool.server_id == server.id,
            MCPTool.workspace_id == ctx.workspace.id,
            MCPTool.name == tool_name,
        )
        .first()
    )
    if tool is not None and not tool.is_enabled:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This MCP tool is disabled")

    try:
        execution, tool_call, result = await execute_mcp_tool_recorded(
            db,
            server,
            tool,
            tool_name,
            payload.arguments,
            actor_user_id=ctx.user.id,
            ip_address=request.client.host if request.client else None,
            settings=settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    return MCPToolExecuteResponse(
        tool_call_id=tool_call.id,
        execution_id=execution.id,
        server_name=server.name,
        tool_name=tool_name,
        success=result.success,
        is_error=result.is_error,
        duration_ms=result.duration_ms,
        structured_output=result.structured_output,
        content=result.content,
        error_message=result.error_message,
    )


@router.delete("/servers/{server_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_mcp_server(
    server_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> None:
    server = _get_workspace_server(db, ctx.workspace.id, server_id)
    server_name = server.name
    db.delete(server)
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="mcp.server_deleted",
        resource_type="mcp_server",
        resource_id=str(server_id),
        details={"name": server_name},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
