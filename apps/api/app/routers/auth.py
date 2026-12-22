"""Authentication and workspace endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import (
    AuthContext,
    create_access_token,
    get_auth_context,
    hash_password,
    verify_password,
)
from app.config import Settings
from app.db import get_db
from app.models import InstitutionProfile, User, Workspace, WorkspaceMember
from app.schemas import (
    AuthMeResponse,
    AuthTokenResponse,
    LoginRequest,
    RegisterRequest,
    UserOut,
    WorkspaceCreateRequest,
    WorkspaceOut,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, display_name=user.display_name)


def _ws_out(ws: Workspace) -> WorkspaceOut:
    return WorkspaceOut(id=ws.id, name=ws.name, owner_id=ws.owner_id)


@router.post("/register", response_model=AuthTokenResponse, status_code=status.HTTP_201_CREATED)
def register(
    payload: RegisterRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    settings: Settings = request.app.state.settings
    email = payload.email.strip().lower()
    existing = db.scalar(select(User).where(User.email == email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Email already registered"
        )

    user = User(
        email=email,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.flush()

    workspace = Workspace(name=payload.workspace_name.strip(), owner_id=user.id)
    db.add(workspace)
    db.flush()

    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
    db.add(InstitutionProfile(workspace_id=workspace.id, access_mode="none"))
    db.commit()
    db.refresh(user)
    db.refresh(workspace)

    token = create_access_token(user.id, user.email, settings.secret_key)
    return AuthTokenResponse(
        access_token=token,
        user=_user_out(user),
        workspace=_ws_out(workspace),
    )


@router.post("/login", response_model=AuthTokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    settings: Settings = request.app.state.settings
    email = payload.email.strip().lower()
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password"
        )

    member = db.scalar(select(WorkspaceMember).where(WorkspaceMember.user_id == user.id))
    workspace = db.get(Workspace, member.workspace_id) if member else None
    if workspace is None:
        workspace = Workspace(name=f"{user.display_name} Lab", owner_id=user.id)
        db.add(workspace)
        db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
        db.add(InstitutionProfile(workspace_id=workspace.id, access_mode="none"))
        db.commit()
        db.refresh(workspace)

    token = create_access_token(user.id, user.email, settings.secret_key)
    return AuthTokenResponse(
        access_token=token,
        user=_user_out(user),
        workspace=_ws_out(workspace),
    )


@router.get("/me", response_model=AuthMeResponse)
def get_me(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> AuthMeResponse:
    memberships = db.scalars(
        select(WorkspaceMember).where(WorkspaceMember.user_id == ctx.user.id)
    ).all()
    ws_ids = [m.workspace_id for m in memberships]
    workspaces = (
        db.scalars(select(Workspace).where(Workspace.id.in_(ws_ids))).all() if ws_ids else []
    )
    return AuthMeResponse(
        auth_mode=ctx.auth_mode,
        user=_user_out(ctx.user),
        workspace=_ws_out(ctx.workspace),
        workspaces=[_ws_out(w) for w in workspaces],
    )


@router.get("/workspaces", response_model=list[WorkspaceOut])
def list_workspaces(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[WorkspaceOut]:
    memberships = db.scalars(
        select(WorkspaceMember).where(WorkspaceMember.user_id == ctx.user.id)
    ).all()
    ws_ids = [m.workspace_id for m in memberships]
    workspaces = (
        db.scalars(select(Workspace).where(Workspace.id.in_(ws_ids))).all() if ws_ids else []
    )
    return [_ws_out(w) for w in workspaces]


@router.post("/workspaces", response_model=WorkspaceOut, status_code=status.HTTP_201_CREATED)
def create_workspace(
    payload: WorkspaceCreateRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> WorkspaceOut:
    ws = Workspace(name=payload.name.strip(), owner_id=ctx.user.id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=ctx.user.id, role="owner"))
    db.add(InstitutionProfile(workspace_id=ws.id, access_mode="none"))
    db.commit()
    db.refresh(ws)
    return _ws_out(ws)
