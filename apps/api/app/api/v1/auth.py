"""Authentication endpoints (local JWT + Supabase Auth token compatibility)."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.core.security import create_access_token, hash_password, verify_password
from app.db.models import Member, User, Workspace
from app.db.session import get_db
from app.schemas.common import AuthResponse, LoginRequest, RegisterRequest, UserOut, WorkspaceWithRoleOut
from app.services.workspace_service import create_workspace_for_user, record_audit_log

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _list_user_workspaces(db: Session, user: User) -> list[WorkspaceWithRoleOut]:
    rows = (
        db.query(Workspace, Member.role)
        .join(Member, Member.workspace_id == Workspace.id)
        .filter(Member.user_id == user.id)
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


@router.post("/register", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    email = payload.email.lower().strip()
    existing = db.query(User).filter(User.email == email).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email is already registered")

    user = User(
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        auth_provider="local",
        is_active=True,
    )
    db.add(user)
    db.flush()

    ip = request.client.host if request.client else None
    ws_name = payload.workspace_name.strip() if payload.workspace_name else f"{user.full_name}'s Workspace"
    workspace = create_workspace_for_user(db, user=user, name=ws_name, ip_address=ip)
    record_audit_log(
        db,
        workspace_id=workspace.id,
        actor_user_id=user.id,
        action="auth.registered",
        resource_type="user",
        resource_id=str(user.id),
        details={"email": email},
        ip_address=ip,
    )
    db.commit()
    db.refresh(user)

    token = create_access_token(str(user.id), user.email, user.full_name, settings=settings)
    return AuthResponse(
        access_token=token,
        auth_mode=settings.AUTH_MODE,
        user=UserOut.model_validate(user),
        workspaces=_list_user_workspaces(db, user),
    )


@router.post("/login", response_model=AuthResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthResponse:
    email = payload.email.lower().strip()
    user = db.query(User).filter(User.email == email).first()
    if user is None or not verify_password(payload.password, user.password_hash or ""):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is disabled")

    workspaces = _list_user_workspaces(db, user)
    ip = request.client.host if request.client else None
    record_audit_log(
        db,
        workspace_id=workspaces[0].id if workspaces else None,
        actor_user_id=user.id,
        action="auth.login",
        resource_type="user",
        resource_id=str(user.id),
        ip_address=ip,
    )
    db.commit()

    token = create_access_token(str(user.id), user.email, user.full_name, settings=settings)
    return AuthResponse(
        access_token=token,
        auth_mode=settings.AUTH_MODE,
        user=UserOut.model_validate(user),
        workspaces=workspaces,
    )


@router.get("/me")
def me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    return {
        "auth_mode": settings.AUTH_MODE,
        "user": UserOut.model_validate(current_user),
        "workspaces": _list_user_workspaces(db, current_user),
    }
