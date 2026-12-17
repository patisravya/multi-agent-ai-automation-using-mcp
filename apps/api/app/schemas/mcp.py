"""Pydantic schemas for MCP Server registration, discovery, health, and tool execution."""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.common import ORMModel


class MCPServerCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    provider: str = Field(default="custom", max_length=64)
    transport: Literal["stdio", "streamable_http"]
    endpoint_or_command: str = Field(min_length=1, max_length=512)
    args: list[str] = Field(default_factory=list)
    env_vars: dict[str, str] = Field(default_factory=dict)
    headers: dict[str, str] = Field(default_factory=dict)
    credentials: dict[str, str] = Field(default_factory=dict)
    is_mock: bool = False
    auto_discover: bool = True


class MCPPresetConnectRequest(BaseModel):
    preset_id: Literal["agentflow-mcp", "github-mcp", "gmail-mcp", "gcalendar-mcp"]
    name: str | None = Field(default=None, min_length=2, max_length=120)
    credentials: dict[str, str] = Field(default_factory=dict)
    auto_discover: bool = True


class MCPToolOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    server_id: uuid.UUID
    name: str
    description: str
    input_schema: dict[str, Any]
    risk_level: str
    is_enabled: bool
    created_at: datetime
    updated_at: datetime


class MCPServerDetailOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    provider: str
    transport: str
    endpoint_or_command: str
    args: list[str]
    status: str
    protocol_version: str | None
    capabilities: dict[str, Any]
    config: dict[str, Any]
    is_mock: bool
    last_health_check_at: datetime | None
    last_error: str | None
    tool_count: int = 0
    has_credentials: bool = False
    created_at: datetime


class MCPDiscoveryResponse(BaseModel):
    server: MCPServerDetailOut
    tools: list[MCPToolOut]
    resources: list[dict[str, Any]]
    prompts: list[dict[str, Any]]


class MCPHealthResponse(BaseModel):
    server_id: uuid.UUID
    status: str
    healthy: bool
    latency_ms: int
    protocol_version: str | None = None
    error: str | None = None


class MCPToolExecuteRequest(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


class MCPToolExecuteResponse(BaseModel):
    tool_call_id: uuid.UUID
    execution_id: uuid.UUID
    server_name: str
    tool_name: str
    success: bool
    is_error: bool
    duration_ms: int
    structured_output: Any
    content: list[dict[str, Any]]
    error_message: str | None = None
