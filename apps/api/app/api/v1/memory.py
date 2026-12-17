"""Workspace- and user-scoped AI Memory and preference endpoints with sensitive data protection."""

import re
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, get_workspace_context, require_workspace_roles
from app.core.security import redact_secrets
from app.db.models import Memory
from app.db.session import get_db
from app.schemas.common import MemoryOut
from app.services.workspace_service import record_audit_log

router = APIRouter(prefix="/memories", tags=["Agent Memory"])

SENSITIVE_PII_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{12,}|ghp_[A-Za-z0-9]{12,}|nvapi-[A-Za-z0-9_-]{12,}|"
    r"AIza[A-Za-z0-9_-]{12,}|\b\d{3}-\d{2}-\d{4}\b|\bpassword\s*[:=]\s*\S+)",
    re.IGNORECASE,
)


class MemoryCreateRequest(BaseModel):
    category: Literal["user_preference", "agent_memory", "workflow_history", "execution_summary"] = "agent_memory"
    memory_key: str = Field(min_length=2, max_length=160)
    content: str = Field(min_length=1, max_length=8000)
    scope: Literal["user", "workspace"] = "user"
    agent_id: uuid.UUID | None = None
    metadata_json: dict[str, Any] = Field(default_factory=dict)


class MemoryUpdateRequest(BaseModel):
    content: str | None = Field(default=None, min_length=1, max_length=8000)
    metadata_json: dict[str, Any] | None = None


@router.get("", response_model=list[MemoryOut])
def list_or_search_memories(
    category: str | None = None,
    q: str | None = None,
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[MemoryOut]:
    query = db.query(Memory).filter(
        Memory.workspace_id == ctx.workspace.id,
        (Memory.user_id.is_(None)) | (Memory.user_id == ctx.user.id),
    )
    if category:
        query = query.filter(Memory.category == category)
    if q:
        pattern = f"%{q.strip()}%"
        query = query.filter((Memory.memory_key.ilike(pattern)) | (Memory.content.ilike(pattern)))
    rows = query.order_by(Memory.updated_at.desc()).limit(100).all()
    return [MemoryOut.model_validate(m) for m in rows]


@router.post("", response_model=MemoryOut, status_code=status.HTTP_201_CREATED)
def create_memory(
    payload: MemoryCreateRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> MemoryOut:
    if SENSITIVE_PII_PATTERN.search(payload.content):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Refused to store potential secret, token, password, or SSN in Agent Memory.",
        )

    mem = Memory(
        workspace_id=ctx.workspace.id,
        user_id=ctx.user.id if payload.scope == "user" else None,
        agent_id=payload.agent_id,
        category=payload.category,
        memory_key=payload.memory_key.strip(),
        content=payload.content.strip(),
        metadata_json=redact_secrets(payload.metadata_json),
    )
    db.add(mem)
    db.flush()
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="memory.created",
        resource_type="memory",
        resource_id=str(mem.id),
        details={"category": mem.category, "scope": payload.scope, "key": mem.memory_key},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(mem)
    return MemoryOut.model_validate(mem)


@router.patch("/{memory_id}", response_model=MemoryOut)
def update_memory(
    memory_id: uuid.UUID,
    payload: MemoryUpdateRequest,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> MemoryOut:
    mem = (
        db.query(Memory)
        .filter(
            Memory.id == memory_id,
            Memory.workspace_id == ctx.workspace.id,
            (Memory.user_id.is_(None)) | (Memory.user_id == ctx.user.id),
        )
        .first()
    )
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")

    if payload.content is not None:
        if SENSITIVE_PII_PATTERN.search(payload.content):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Refused to store potential secret, token, password, or SSN in Agent Memory.",
            )
        mem.content = payload.content.strip()
    if payload.metadata_json is not None:
        mem.metadata_json = redact_secrets(payload.metadata_json)

    db.commit()
    db.refresh(mem)
    return MemoryOut.model_validate(mem)


@router.delete("/{memory_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_memory(
    memory_id: uuid.UUID,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin", "operator")),
    db: Session = Depends(get_db),
) -> None:
    mem = (
        db.query(Memory)
        .filter(
            Memory.id == memory_id,
            Memory.workspace_id == ctx.workspace.id,
            (Memory.user_id.is_(None)) | (Memory.user_id == ctx.user.id),
        )
        .first()
    )
    if mem is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Memory not found")
    db.delete(mem)
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="memory.deleted",
        resource_type="memory",
        resource_id=str(memory_id),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
