"""Database-backed MCP lifecycle service bridging MCPClientManager and SQLAlchemy models."""

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import CredentialCipher, redact_secrets
from app.db.models import Execution, MCPServer, MCPTool, ToolCall
from app.mcp_core.client_manager import MCPClientManager, MCPDiscoveryResult, MCPServerSpec
from app.services.workspace_service import record_audit_log


def build_spec_from_server(server: MCPServer, settings: Settings | None = None) -> MCPServerSpec:
    cfg = settings or get_settings()
    cipher = CredentialCipher(cfg)
    credentials = cipher.decrypt_dict(server.encrypted_credentials)
    srv_cfg = server.config or {}
    return MCPServerSpec(
        transport=server.transport,
        endpoint_or_command=server.endpoint_or_command,
        args=list(server.args or []),
        env_vars={str(k): str(v) for k, v in (srv_cfg.get("env_vars") or {}).items()},
        credentials={str(k): str(v) for k, v in credentials.items()},
        headers={str(k): str(v) for k, v in (srv_cfg.get("headers") or {}).items()},
    )


def apply_discovery_to_db(
    db: Session,
    server: MCPServer,
    discovery: MCPDiscoveryResult,
) -> list[MCPTool]:
    now = datetime.now(timezone.utc)
    server.status = "connected"
    server.protocol_version = discovery.protocol_version
    server.capabilities = discovery.capabilities
    server.last_health_check_at = now
    server.last_error = None
    server.config = {
        **(server.config or {}),
        "server_info": {"name": discovery.server_name, "version": discovery.server_version},
        "discovered_resources": discovery.resources,
        "discovered_prompts": discovery.prompts,
    }

    existing_by_name = {
        t.name: t
        for t in db.query(MCPTool).filter(MCPTool.server_id == server.id).all()
    }
    discovered_names = {t.name for t in discovery.tools}

    for stale_name, stale_tool in existing_by_name.items():
        if stale_name not in discovered_names:
            db.delete(stale_tool)

    persisted_tools: list[MCPTool] = []
    for dt in discovery.tools:
        if dt.name in existing_by_name:
            tool = existing_by_name[dt.name]
            tool.description = dt.description
            tool.input_schema = dt.input_schema
            tool.risk_level = dt.risk_level
        else:
            tool = MCPTool(
                workspace_id=server.workspace_id,
                server_id=server.id,
                name=dt.name,
                description=dt.description,
                input_schema=dt.input_schema,
                risk_level=dt.risk_level,
                is_enabled=True,
            )
            db.add(tool)
        persisted_tools.append(tool)

    db.flush()
    return persisted_tools


async def discover_and_sync_server(
    db: Session,
    server: MCPServer,
    *,
    actor_user_id: uuid.UUID | None,
    ip_address: str | None = None,
    manager: MCPClientManager | None = None,
    settings: Settings | None = None,
) -> tuple[MCPDiscoveryResult, list[MCPTool]]:
    client = manager or MCPClientManager()
    spec = build_spec_from_server(server, settings=settings)

    try:
        discovery = await client.discover(spec)
    except Exception as exc:
        server.status = "error"
        server.last_health_check_at = datetime.now(timezone.utc)
        server.last_error = str(redact_secrets(str(exc)))
        record_audit_log(
            db,
            workspace_id=server.workspace_id,
            actor_user_id=actor_user_id,
            action="mcp.discover_failed",
            resource_type="mcp_server",
            resource_id=str(server.id),
            status="error",
            details={"name": server.name, "error": server.last_error},
            ip_address=ip_address,
        )
        db.commit()
        raise

    tools = apply_discovery_to_db(db, server, discovery)
    record_audit_log(
        db,
        workspace_id=server.workspace_id,
        actor_user_id=actor_user_id,
        action="mcp.discovered",
        resource_type="mcp_server",
        resource_id=str(server.id),
        details={
            "name": server.name,
            "protocol_version": discovery.protocol_version,
            "tool_count": len(tools),
            "resource_count": len(discovery.resources),
            "prompt_count": len(discovery.prompts),
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(server)
    for t in tools:
        db.refresh(t)
    return discovery, tools


async def execute_mcp_tool_recorded(
    db: Session,
    server: MCPServer,
    tool: MCPTool | None,
    tool_name: str,
    arguments: dict[str, Any],
    *,
    actor_user_id: uuid.UUID | None,
    ip_address: str | None = None,
    manager: MCPClientManager | None = None,
    settings: Settings | None = None,
) -> tuple[Execution, ToolCall, Any]:
    client = manager or MCPClientManager()
    spec = build_spec_from_server(server, settings=settings)
    input_schema = tool.input_schema if tool is not None else None

    # Validate before creating execution record
    client.validate_tool_arguments(arguments, input_schema)

    now = datetime.now(timezone.utc)
    execution = Execution(
        workspace_id=server.workspace_id,
        triggered_by=actor_user_id,
        status="running",
        trigger_type="mcp_manual",
        input_payload=redact_secrets({"server": server.name, "tool": tool_name, "arguments": arguments}),
        current_step=f"mcp:{server.name}/{tool_name}",
        started_at=now,
    )
    db.add(execution)
    db.flush()

    result = await client.call_tool(spec, tool_name, arguments=arguments, input_schema=input_schema)

    done_at = datetime.now(timezone.utc)
    execution.status = "completed" if result.success else "failed"
    execution.duration_ms = result.duration_ms
    execution.completed_at = done_at
    execution.error_message = result.error_message
    execution.output_payload = {"structured_output": result.structured_output}

    tool_call = ToolCall(
        workspace_id=server.workspace_id,
        execution_id=execution.id,
        server_name=server.name,
        tool_name=tool_name,
        arguments=redact_secrets(arguments),
        result={"structured_output": result.structured_output, "content": result.content},
        status="completed" if result.success else "failed",
        duration_ms=result.duration_ms,
        error_message=result.error_message,
    )
    db.add(tool_call)

    record_audit_log(
        db,
        workspace_id=server.workspace_id,
        actor_user_id=actor_user_id,
        action="mcp.tool_executed",
        resource_type="mcp_tool",
        resource_id=str(tool.id) if tool else tool_name,
        status="success" if result.success else "error",
        details={
            "server_name": server.name,
            "tool_name": tool_name,
            "is_mock": server.is_mock,
            "duration_ms": result.duration_ms,
        },
        ip_address=ip_address,
    )
    db.commit()
    db.refresh(tool_call)
    return execution, tool_call, result
