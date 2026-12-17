"""Typed orchestration state and structured planning schemas for LangGraph agents."""

from typing import Any, Literal, TypedDict

from pydantic import BaseModel, Field


class PlanStep(BaseModel):
    step_id: str
    title: str
    agent_type: Literal["research", "execution", "verification"] = "execution"
    depends_on: list[str] = Field(default_factory=list)
    server_name: str | None = None
    tool_name: str | None = None
    arguments: dict[str, Any] = Field(default_factory=dict)
    rationale: str = ""


class ExecutionPlan(BaseModel):
    goal: str
    steps: list[PlanStep] = Field(default_factory=list)
    summary: str = ""


class AgentTraceEvent(BaseModel):
    agent: str
    action: str
    status: str
    details: dict[str, Any] = Field(default_factory=dict)
    tokens_used: int = 0
    model_provider: str | None = None
    is_mock: bool = False


class OrchestrationState(TypedDict, total=False):
    workspace_id: str
    user_id: str
    execution_id: str
    user_request: str
    available_tools: list[dict[str, Any]]
    workspace_settings: dict[str, Any]
    pre_approved_tools: list[str]
    agent_configs: dict[str, dict[str, Any]]
    force_mock: bool

    # Runtime orchestration state
    status: str
    next_stage: str
    guardrail_blocked: bool
    guardrail_reason: str | None
    plan: dict[str, Any]
    research_findings: list[dict[str, Any]]
    tool_results: list[dict[str, Any]]
    pending_approvals: list[dict[str, Any]]
    errors: list[dict[str, Any]]
    retry_count: int
    verified: bool
    verification_summary: str
    final_output: dict[str, Any]
    total_tokens: int
    is_mock: bool
    events: list[dict[str, Any]]
