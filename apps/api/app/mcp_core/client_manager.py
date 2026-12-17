"""Genuine MCP Client Manager supporting STDIO and Streamable HTTP transports."""

from __future__ import annotations

import asyncio
import json
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, AsyncIterator

import httpx2
import jsonschema
from mcp import ClientSession, MCPError, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client

from app.core.security import redact_secrets
from app.mcp_core.security import (
    build_safe_stdio_env,
    classify_tool_risk,
    validate_mcp_transport_target,
)


@dataclass
class MCPServerSpec:
    transport: str  # "stdio" | "streamable_http"
    endpoint_or_command: str
    args: list[str] = field(default_factory=list)
    env_vars: dict[str, str] = field(default_factory=dict)
    credentials: dict[str, str] = field(default_factory=dict)
    headers: dict[str, str] = field(default_factory=dict)
    timeout_seconds: float = 20.0


@dataclass
class MCPDiscoveredTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    risk_level: str


@dataclass
class MCPDiscoveryResult:
    protocol_version: str
    server_name: str
    server_version: str
    capabilities: dict[str, Any]
    tools: list[MCPDiscoveredTool]
    resources: list[dict[str, Any]]
    prompts: list[dict[str, Any]]


@dataclass
class MCPHealthResult:
    healthy: bool
    latency_ms: int
    protocol_version: str | None = None
    error: str | None = None


@dataclass
class MCPToolCallResult:
    success: bool
    is_error: bool
    content: list[dict[str, Any]]
    structured_output: Any
    duration_ms: int
    error_message: str | None = None


class MCPClientManager:
    """Manages genuine MCP protocol sessions, capability negotiation, discovery, and tool calls."""

    @asynccontextmanager
    async def open_session(
        self, spec: MCPServerSpec
    ) -> AsyncIterator[tuple[ClientSession, Any]]:
        validate_mcp_transport_target(spec.transport, spec.endpoint_or_command, spec.args)

        if spec.transport == "stdio":
            params = StdioServerParameters(
                command=spec.endpoint_or_command,
                args=spec.args,
                env=build_safe_stdio_env(spec.credentials, spec.env_vars),
            )
            async with stdio_client(params) as (read_stream, write_stream):
                async with ClientSession(read_stream, write_stream) as session:
                    init_result = await asyncio.wait_for(
                        session.initialize(), timeout=spec.timeout_seconds
                    )
                    yield session, init_result
            return

        if spec.transport == "streamable_http":
            merged_headers = {**spec.headers}
            bearer = spec.credentials.get("BEARER_TOKEN") or spec.credentials.get("API_KEY")
            if bearer and "Authorization" not in merged_headers:
                merged_headers["Authorization"] = f"Bearer {bearer}"

            async with httpx2.AsyncClient(
                headers=merged_headers,
                timeout=spec.timeout_seconds,
            ) as http_client:
                async with streamable_http_client(
                    spec.endpoint_or_command,
                    http_client=http_client,
                ) as (read_stream, write_stream):
                    async with ClientSession(read_stream, write_stream) as session:
                        init_result = await asyncio.wait_for(
                            session.initialize(), timeout=spec.timeout_seconds
                        )
                        yield session, init_result
            return

        raise ValueError(f"Unsupported transport: {spec.transport}")

    async def discover(self, spec: MCPServerSpec) -> MCPDiscoveryResult:
        async with self.open_session(spec) as (session, init_result):
            capabilities_dict = (
                init_result.capabilities.model_dump(exclude_none=True)
                if getattr(init_result, "capabilities", None) is not None
                else {}
            )
            server_info = getattr(init_result, "server_info", None) or getattr(init_result, "serverInfo", None)

            tools_resp = await asyncio.wait_for(session.list_tools(), timeout=spec.timeout_seconds)
            tools = [
                MCPDiscoveredTool(
                    name=t.name,
                    description=t.description or "",
                    input_schema=(getattr(t, "input_schema", None) or getattr(t, "inputSchema", None) or {"type": "object", "properties": {}}),
                    risk_level=classify_tool_risk(t.name, t.description or ""),
                )
                for t in tools_resp.tools
            ]

            resources: list[dict[str, Any]] = []
            if capabilities_dict.get("resources") is not None:
                try:
                    res_resp = await asyncio.wait_for(
                        session.list_resources(), timeout=spec.timeout_seconds
                    )
                    resources = [
                        {
                            "uri": str(r.uri),
                            "name": r.name,
                            "description": r.description or "",
                            "mime_type": getattr(r, "mime_type", None) or getattr(r, "mimeType", None),
                        }
                        for r in res_resp.resources
                    ]
                except MCPError:
                    resources = []

            prompts: list[dict[str, Any]] = []
            if capabilities_dict.get("prompts") is not None:
                try:
                    prompts_resp = await asyncio.wait_for(
                        session.list_prompts(), timeout=spec.timeout_seconds
                    )
                    prompts = [
                        {
                            "name": p.name,
                            "description": p.description or "",
                            "arguments": [
                                a.model_dump(exclude_none=True) for a in (p.arguments or [])
                            ],
                        }
                        for p in prompts_resp.prompts
                    ]
                except MCPError:
                    prompts = []

            protocol_version = getattr(init_result, "protocol_version", None) or getattr(init_result, "protocolVersion", "")
            return MCPDiscoveryResult(
                protocol_version=str(protocol_version),
                server_name=getattr(server_info, "name", "") or "",
                server_version=getattr(server_info, "version", "") or "",
                capabilities=capabilities_dict,
                tools=tools,
                resources=resources,
                prompts=prompts,
            )

    async def health_check(self, spec: MCPServerSpec) -> MCPHealthResult:
        started = time.perf_counter()
        try:
            async with self.open_session(spec) as (session, init_result):
                await asyncio.wait_for(session.send_ping(), timeout=spec.timeout_seconds)
                elapsed = int((time.perf_counter() - started) * 1000)
                protocol_version = getattr(init_result, "protocol_version", None) or getattr(init_result, "protocolVersion", "")
                return MCPHealthResult(
                    healthy=True,
                    latency_ms=elapsed,
                    protocol_version=str(protocol_version),
                )
        except Exception as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            return MCPHealthResult(
                healthy=False,
                latency_ms=elapsed,
                error=str(redact_secrets(str(exc))),
            )

    def validate_tool_arguments(
        self, arguments: dict[str, Any], input_schema: dict[str, Any] | None
    ) -> None:
        if not input_schema:
            return
        try:
            jsonschema.validate(instance=arguments, schema=input_schema)
        except jsonschema.ValidationError as exc:
            raise ValueError(f"Tool arguments failed schema validation: {exc.message}") from exc

    async def call_tool(
        self,
        spec: MCPServerSpec,
        tool_name: str,
        arguments: dict[str, Any] | None = None,
        input_schema: dict[str, Any] | None = None,
    ) -> MCPToolCallResult:
        args = arguments or {}
        self.validate_tool_arguments(args, input_schema)

        started = time.perf_counter()
        try:
            async with self.open_session(spec) as (session, _):
                result = await asyncio.wait_for(
                    session.call_tool(tool_name, arguments=args),
                    timeout=spec.timeout_seconds,
                )
            elapsed = int((time.perf_counter() - started) * 1000)

            parsed_blocks: list[dict[str, Any]] = []
            structured: Any = getattr(result, "structured_content", None)
            if structured is None:
                structured = getattr(result, "structuredContent", None)

            for block in getattr(result, "content", []) or []:
                block_dict = block.model_dump(exclude_none=True) if hasattr(block, "model_dump") else {"raw": str(block)}
                parsed_blocks.append(block_dict)
                if structured is None and block_dict.get("type") == "text":
                    text_val = block_dict.get("text", "")
                    try:
                        structured = json.loads(text_val)
                    except (ValueError, TypeError):
                        structured = text_val

            is_error = bool(getattr(result, "is_error", False) or getattr(result, "isError", False))
            err_msg = None
            if is_error:
                err_msg = str(structured or parsed_blocks)

            return MCPToolCallResult(
                success=not is_error,
                is_error=is_error,
                content=redact_secrets(parsed_blocks),
                structured_output=redact_secrets(structured),
                duration_ms=elapsed,
                error_message=err_msg,
            )
        except asyncio.TimeoutError:
            elapsed = int((time.perf_counter() - started) * 1000)
            return MCPToolCallResult(
                success=False,
                is_error=True,
                content=[],
                structured_output=None,
                duration_ms=elapsed,
                error_message=f"MCP tool '{tool_name}' timed out after {spec.timeout_seconds}s",
            )
        except Exception as exc:
            elapsed = int((time.perf_counter() - started) * 1000)
            return MCPToolCallResult(
                success=False,
                is_error=True,
                content=[],
                structured_output=None,
                duration_ms=elapsed,
                error_message=str(redact_secrets(str(exc))),
            )
