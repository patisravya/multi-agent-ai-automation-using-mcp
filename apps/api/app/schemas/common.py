"""Pydantic schemas for Phase 1 APIs."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# --- Auth ---
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=200)
    workspace_name: str | None = Field(default=None, min_length=2, max_length=160)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(ORMModel):
    id: uuid.UUID
    email: EmailStr
    full_name: str
    auth_provider: str
    is_active: bool
    preferences: dict[str, Any]
    created_at: datetime


class WorkspaceOut(ORMModel):
    id: uuid.UUID
    name: str
    slug: str
    owner_id: uuid.UUID
    settings: dict[str, Any]
    created_at: datetime


class WorkspaceWithRoleOut(WorkspaceOut):
    role: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    auth_mode: str
    user: UserOut
    workspaces: list[WorkspaceWithRoleOut]


# --- Workspaces & Members ---
class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    settings: dict[str, Any] = Field(default_factory=dict)


class WorkspaceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    settings: dict[str, Any] | None = None


class MemberOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID
    role: str
    user_email: str | None = None
    user_full_name: str | None = None
    created_at: datetime


class MemberInviteRequest(BaseModel):
    email: EmailStr
    role: str = Field(default="operator", pattern="^(admin|operator|viewer)$")


# --- Agents ---
class AgentOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    slug: str
    agent_type: str
    description: str
    system_prompt: str
    model_provider: str
    model_name: str
    temperature: float
    max_steps: int
    is_enabled: bool
    allowed_tools: list[str]
    config: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class AgentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    agent_type: str = Field(min_length=2, max_length=48)
    description: str = ""
    system_prompt: str = ""
    model_provider: str = "nvidia_nim"
    model_name: str = "nvidia/llama-3.1-nemotron-70b-instruct"
    temperature: float = Field(default=0.2, ge=0.0, le=2.0)
    max_steps: int = Field(default=12, ge=1, le=50)
    is_enabled: bool = True
    allowed_tools: list[str] = Field(default_factory=list)


class AgentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    system_prompt: str | None = None
    model_provider: str | None = None
    model_name: str | None = None
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)
    max_steps: int | None = Field(default=None, ge=1, le=50)
    is_enabled: bool | None = None
    allowed_tools: list[str] | None = None


# --- Workflows ---
class WorkflowOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    description: str
    source_prompt: str | None
    version: int
    status: str
    definition: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class WorkflowCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str = ""
    source_prompt: str | None = None
    definition: dict[str, Any] = Field(default_factory=lambda: {"nodes": [], "edges": []})


# --- MCP ---
class MCPServerOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    provider: str
    transport: str
    endpoint_or_command: str
    status: str
    protocol_version: str | None
    capabilities: dict[str, Any]
    is_mock: bool
    last_health_check_at: datetime | None
    last_error: str | None
    tool_count: int = 0
    created_at: datetime


class MarketplaceEntry(BaseModel):
    id: str
    name: str
    provider: str
    category: str
    transport: str
    description: str
    auth_required: bool
    phase_status: str
    tools_preview: list[str]


# --- Executions, Approvals, Memories, Traces, Schedules, Audit ---
class ExecutionOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    workflow_id: uuid.UUID | None
    status: str
    trigger_type: str
    current_step: str | None
    error_message: str | None
    total_tokens: int
    duration_ms: int | None
    started_at: datetime | None
    completed_at: datetime | None
    created_at: datetime


class ApprovalOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    execution_id: uuid.UUID
    policy_classification: str
    action_description: str
    requested_permissions: dict[str, Any]
    status: str
    decision_note: str | None
    expires_at: datetime | None
    decided_at: datetime | None
    created_at: datetime


class MemoryOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    user_id: uuid.UUID | None
    agent_id: uuid.UUID | None
    category: str
    memory_key: str
    content: str
    metadata_json: dict[str, Any]
    created_at: datetime


class TraceOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    execution_id: uuid.UUID | None
    trace_id: str
    span_id: str
    span_name: str
    agent_name: str | None
    model_provider: str | None
    token_count: int
    duration_ms: int
    status: str
    attributes: dict[str, Any]
    created_at: datetime


class ScheduleOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID
    workflow_id: uuid.UUID
    name: str
    cron_expression: str
    timezone: str
    is_enabled: bool
    last_run_at: datetime | None
    next_run_at: datetime | None
    created_at: datetime


class AuditLogOut(ORMModel):
    id: uuid.UUID
    workspace_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    status: str
    details: dict[str, Any]
    ip_address: str | None
    created_at: datetime


class OverviewKPIs(BaseModel):
    total_agents: int
    enabled_agents: int
    total_workflows: int
    connected_mcp_servers: int
    total_executions: int
    running_executions: int
    pending_approvals: int
    total_tokens_consumed: int
    recent_executions: list[ExecutionOut]
    recent_audit_logs: list[AuditLogOut]
    daily_activity: list[dict[str, Any]]
