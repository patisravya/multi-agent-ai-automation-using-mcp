"""Workspace lifecycle, default specialized agent seeding, and immutable audit logging."""

import re
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.security import redact_secrets
from app.db.models import Agent, AuditLog, Member, User, Workspace

DEFAULT_SPECIALIZED_AGENTS: list[dict[str, Any]] = [
    {
        "name": "Supervisor Agent",
        "slug": "supervisor-agent",
        "agent_type": "supervisor",
        "description": "Coordinates multi-agent execution, resolves dependencies, and manages shared execution state.",
        "system_prompt": "You are the Supervisor Agent. Decompose objectives, coordinate specialist agents, and maintain strict state invariants.",
        "model_provider": "nvidia_nim",
        "model_name": "nvidia/llama-3.1-nemotron-70b-instruct",
        "temperature": 0.1,
        "max_steps": 15,
    },
    {
        "name": "Planner Agent",
        "slug": "planner-agent",
        "agent_type": "planner",
        "description": "Converts natural-language requests into validated, dependency-ordered workflow graphs.",
        "system_prompt": "You are the Planner Agent. Produce structured JSON task plans with explicit dependencies and required MCP tools.",
        "model_provider": "nvidia_nim",
        "model_name": "nvidia/llama-3.1-nemotron-70b-instruct",
        "temperature": 0.15,
        "max_steps": 10,
    },
    {
        "name": "Research Agent",
        "slug": "research-agent",
        "agent_type": "research",
        "description": "Gathers context using authorized read-only MCP tools and produces structured findings.",
        "system_prompt": "You are the Research Agent. Collect verified evidence from authorized tools without mutating external state.",
        "model_provider": "nvidia_nim",
        "model_name": "nvidia/llama-3.1-nemotron-70b-instruct",
        "temperature": 0.2,
        "max_steps": 12,
    },
    {
        "name": "Execution Agent",
        "slug": "execution-agent",
        "agent_type": "execution",
        "description": "Invokes authorized MCP tools, validates input schemas, and records structured tool results.",
        "system_prompt": "You are the Execution Agent. Execute only policy-approved MCP tool calls with strictly validated arguments.",
        "model_provider": "nvidia_nim",
        "model_name": "nvidia/llama-3.1-nemotron-70b-instruct",
        "temperature": 0.1,
        "max_steps": 12,
    },
    {
        "name": "Verification Agent",
        "slug": "verification-agent",
        "agent_type": "verification",
        "description": "Validates action outputs, checks consistency against user goals, and detects incomplete steps.",
        "system_prompt": "You are the Verification Agent. Independently verify tool outputs against acceptance criteria and flag discrepancies.",
        "model_provider": "gemini",
        "model_name": "gemini-2.5-flash",
        "temperature": 0.0,
        "max_steps": 8,
    },
    {
        "name": "Recovery Agent",
        "slug": "recovery-agent",
        "agent_type": "recovery",
        "description": "Diagnoses transient errors, retries safe idempotent operations, and proposes fallback strategies.",
        "system_prompt": "You are the Recovery Agent. Diagnose transient failures safely and never bypass authorization or security policies.",
        "model_provider": "nvidia_nim",
        "model_name": "nvidia/llama-3.1-nemotron-70b-instruct",
        "temperature": 0.1,
        "max_steps": 8,
    },
]


def slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return cleaned or "workspace"


def unique_workspace_slug(db: Session, name: str) -> str:
    base = slugify(name)[:120]
    candidate = base
    suffix = 1
    while db.query(Workspace).filter(Workspace.slug == candidate).first() is not None:
        candidate = f"{base}-{suffix}-{uuid.uuid4().hex[:4]}"
        suffix += 1
    return candidate


def seed_default_agents(db: Session, workspace_id: uuid.UUID) -> list[Agent]:
    created: list[Agent] = []
    for spec in DEFAULT_SPECIALIZED_AGENTS:
        agent = Agent(
            workspace_id=workspace_id,
            name=spec["name"],
            slug=spec["slug"],
            agent_type=spec["agent_type"],
            description=spec["description"],
            system_prompt=spec["system_prompt"],
            model_provider=spec["model_provider"],
            model_name=spec["model_name"],
            temperature=spec["temperature"],
            max_steps=spec["max_steps"],
            is_enabled=True,
            allowed_tools=[],
            config={"seeded": True},
        )
        db.add(agent)
        created.append(agent)
    return created


def record_audit_log(
    db: Session,
    *,
    workspace_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    status: str = "success",
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        workspace_id=workspace_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        status=status,
        details=redact_secrets(details or {}),
        ip_address=ip_address,
    )
    db.add(entry)
    return entry


def create_workspace_for_user(
    db: Session,
    *,
    user: User,
    name: str,
    settings: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> Workspace:
    workspace = Workspace(
        name=name.strip(),
        slug=unique_workspace_slug(db, name),
        owner_id=user.id,
        settings=settings
        or {
            "default_approval_policy": "CONTROLLED_WRITE",
            "retention_days": 30,
            "strict_workspace_isolation": True,
        },
    )
    db.add(workspace)
    db.flush()

    membership = Member(
        workspace_id=workspace.id,
        user_id=user.id,
        role="owner",
    )
    db.add(membership)
    seed_default_agents(db, workspace.id)
    record_audit_log(
        db,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action="workspace.created",
        resource_type="workspace",
        resource_id=str(workspace.id),
        details={"name": workspace.name, "slug": workspace.slug},
        ip_address=ip_address,
    )
    return workspace
