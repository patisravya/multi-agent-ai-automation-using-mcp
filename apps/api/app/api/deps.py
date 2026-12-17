"""Authentication, workspace isolation, and RBAC dependencies."""

import uuid
from dataclasses import dataclass
from typing import Callable

import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import decode_access_token
from app.db.models import Member, User, Workspace
from app.db.session import get_db, set_rls_workspace_context
from app.services.workspace_service import create_workspace_for_user

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass
class WorkspaceContext:
    user: User
    workspace: Workspace
    member: Member


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    try:
        payload = decode_access_token(credentials.credentials, settings=settings)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    sub = payload.get("sub")
    if not sub:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token missing subject")

    user: User | None = None
    try:
        user_uuid = uuid.UUID(str(sub))
        user = db.query(User).filter(User.id == user_uuid).first()
    except ValueError:
        user = db.query(User).filter(User.supabase_user_id == str(sub)).first()

    # Auto-provision user record on valid Supabase Auth token
    if user is None and payload.get("iss") != "agentflow-local" and payload.get("email"):
        email = str(payload["email"]).lower()
        user = db.query(User).filter(User.email == email).first()
        if user is None:
            meta = payload.get("user_metadata") or {}
            full_name = meta.get("full_name") or email.split("@")[0]
            user = User(
                email=email,
                full_name=str(full_name)[:200],
                supabase_user_id=str(sub),
                auth_provider="supabase",
                is_active=True,
            )
            db.add(user)
            db.flush()
            create_workspace_for_user(db, user=user, name=f"{user.full_name}'s Workspace")
            db.commit()
            db.refresh(user)

    if user is None or not user.is_active:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account unavailable")

    return user


def get_workspace_context(
    x_workspace_id: str | None = Header(default=None, alias="X-Workspace-ID"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> WorkspaceContext:
    if not x_workspace_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="X-Workspace-ID header is required",
        )

    try:
        workspace_uuid = uuid.UUID(x_workspace_id)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid X-Workspace-ID UUID") from exc

    member = (
        db.query(Member)
        .filter(Member.workspace_id == workspace_uuid, Member.user_id == current_user.id)
        .first()
    )
    if member is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this workspace",
        )

    workspace = db.query(Workspace).filter(Workspace.id == workspace_uuid).first()
    if workspace is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")

    set_rls_workspace_context(db, workspace.id)
    return WorkspaceContext(user=current_user, workspace=workspace, member=member)


def require_workspace_roles(*allowed_roles: str) -> Callable[[WorkspaceContext], WorkspaceContext]:
    def _dependency(ctx: WorkspaceContext = Depends(get_workspace_context)) -> WorkspaceContext:
        if ctx.member.role not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires one of roles: {', '.join(allowed_roles)}",
            )
        return ctx

    return _dependency
