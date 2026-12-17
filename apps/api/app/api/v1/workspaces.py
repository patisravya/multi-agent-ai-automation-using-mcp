"""Workspace management and RBAC membership endpoints."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import WorkspaceContext, get_current_user, get_workspace_context, require_workspace_roles
from app.db.models import Member, User, Workspace
from app.db.session import get_db
from app.schemas.common import (
    MemberInviteRequest,
    MemberOut,
    WorkspaceCreate,
    WorkspaceUpdate,
    WorkspaceWithRoleOut,
)
from app.services.workspace_service import create_workspace_for_user, record_audit_log

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


@router.get("", response_model=list[WorkspaceWithRoleOut])
def list_workspaces(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[WorkspaceWithRoleOut]:
    rows = (
        db.query(Workspace, Member.role)
        .join(Member, Member.workspace_id == Workspace.id)
        .filter(Member.user_id == current_user.id)
        .order_by(Workspace.created_at.asc())
        .all()
    )
    return [
        WorkspaceWithRoleOut(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            owner_id=ws.owner_id,
            settings=ws.settings,
            created_at=ws.created_at,
            role=role,
        )
        for ws, role in rows
    ]


@router.post("", response_model=WorkspaceWithRoleOut, status_code=status.HTTP_201_CREATED)
def create_workspace(
    payload: WorkspaceCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceWithRoleOut:
    ip = request.client.host if request.client else None
    ws = create_workspace_for_user(
        db,
        user=current_user,
        name=payload.name,
        settings=payload.settings or None,
        ip_address=ip,
    )
    db.commit()
    db.refresh(ws)
    return WorkspaceWithRoleOut(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        owner_id=ws.owner_id,
        settings=ws.settings,
        created_at=ws.created_at,
        role="owner",
    )


@router.get("/current", response_model=WorkspaceWithRoleOut)
def get_current_workspace(ctx: WorkspaceContext = Depends(get_workspace_context)) -> WorkspaceWithRoleOut:
    ws = ctx.workspace
    return WorkspaceWithRoleOut(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        owner_id=ws.owner_id,
        settings=ws.settings,
        created_at=ws.created_at,
        role=ctx.member.role,
    )


@router.patch("/current", response_model=WorkspaceWithRoleOut)
def update_current_workspace(
    payload: WorkspaceUpdate,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> WorkspaceWithRoleOut:
    ws = ctx.workspace
    if payload.name is not None:
        ws.name = payload.name.strip()
    if payload.settings is not None:
        ws.settings = {**ws.settings, **payload.settings}

    record_audit_log(
        db,
        workspace_id=ws.id,
        actor_user_id=ctx.user.id,
        action="workspace.updated",
        resource_type="workspace",
        resource_id=str(ws.id),
        details={"updated_fields": payload.model_dump(exclude_none=True)},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(ws)
    return WorkspaceWithRoleOut(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        owner_id=ws.owner_id,
        settings=ws.settings,
        created_at=ws.created_at,
        role=ctx.member.role,
    )


@router.get("/current/members", response_model=list[MemberOut])
def list_members(
    ctx: WorkspaceContext = Depends(get_workspace_context),
    db: Session = Depends(get_db),
) -> list[MemberOut]:
    rows = (
        db.query(Member, User)
        .join(User, User.id == Member.user_id)
        .filter(Member.workspace_id == ctx.workspace.id)
        .order_by(Member.created_at.asc())
        .all()
    )
    return [
        MemberOut(
            id=m.id,
            workspace_id=m.workspace_id,
            user_id=m.user_id,
            role=m.role,
            user_email=u.email,
            user_full_name=u.full_name,
            created_at=m.created_at,
        )
        for m, u in rows
    ]


@router.post("/current/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_member(
    payload: MemberInviteRequest,
    request: Request,
    ctx: WorkspaceContext = Depends(require_workspace_roles("owner", "admin")),
    db: Session = Depends(get_db),
) -> MemberOut:
    target_user = db.query(User).filter(User.email == payload.email.lower().strip()).first()
    if target_user is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No registered user found with that email",
        )

    existing = (
        db.query(Member)
        .filter(Member.workspace_id == ctx.workspace.id, Member.user_id == target_user.id)
        .first()
    )
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User is already a workspace member")

    member = Member(workspace_id=ctx.workspace.id, user_id=target_user.id, role=payload.role)
    db.add(member)
    record_audit_log(
        db,
        workspace_id=ctx.workspace.id,
        actor_user_id=ctx.user.id,
        action="member.added",
        resource_type="member",
        resource_id=str(target_user.id),
        details={"email": target_user.email, "role": payload.role},
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(member)
    return MemberOut(
        id=member.id,
        workspace_id=member.workspace_id,
        user_id=member.user_id,
        role=member.role,
        user_email=target_user.email,
        user_full_name=target_user.full_name,
        created_at=member.created_at,
    )
