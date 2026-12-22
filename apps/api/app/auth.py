"""Authentication and workspace isolation (single-user default + multi-user mode)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db import get_db
from app.models import InstitutionProfile, User, Workspace, WorkspaceMember

LOCAL_DEFAULT_EMAIL = "local@plantlab.local"


def hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return f"scrypt${salt}${derived.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt, expected_hex = stored_hash.split("$", 2)
    except ValueError:
        return False
    if scheme != "scrypt":
        return False
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt.encode("utf-8"),
        n=2**14,
        r=8,
        p=1,
        dklen=32,
    )
    return hmac.compare_digest(derived.hex(), expected_hex)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    padding = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + padding)


def create_access_token(
    user_id: str, email: str, secret_key: str, expires_hours: int = 168
) -> str:
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode("utf-8"))
    exp = int((datetime.now(timezone.utc) + timedelta(hours=expires_hours)).timestamp())
    payload = _b64url_encode(
        json.dumps({"sub": user_id, "email": email, "exp": exp}).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def decode_access_token(token: str, secret_key: str) -> dict[str, object]:
    parts = token.split(".")
    if len(parts) != 3:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token format")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(secret_key.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token signature") from exc
    if not hmac.compare_digest(actual_sig, expected_sig):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token signature")
    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload") from exc
    exp = payload.get("exp")
    if not isinstance(exp, int) or exp < int(datetime.now(timezone.utc).timestamp()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    return payload


def ensure_default_institution_profile(db: Session, workspace_id: str) -> InstitutionProfile:
    profile = db.scalar(
        select(InstitutionProfile).where(InstitutionProfile.workspace_id == workspace_id)
    )
    if profile is None:
        profile = InstitutionProfile(workspace_id=workspace_id, access_mode="none")
        db.add(profile)
        db.commit()
        db.refresh(profile)
    return profile


def ensure_local_single_user(db: Session) -> tuple[User, Workspace]:
    user = db.scalar(select(User).where(User.email == LOCAL_DEFAULT_EMAIL))
    if user is None:
        user = User(
            email=LOCAL_DEFAULT_EMAIL,
            display_name="Local Researcher",
            password_hash=hash_password(secrets.token_urlsafe(24)),
        )
        db.add(user)
        db.flush()
    workspace = db.scalar(select(Workspace).where(Workspace.owner_id == user.id))
    if workspace is None:
        workspace = Workspace(name="Local PlantLab", owner_id=user.id)
        db.add(workspace)
        db.flush()
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
        db.add(InstitutionProfile(workspace_id=workspace.id, access_mode="none"))
    db.commit()
    db.refresh(user)
    db.refresh(workspace)
    return user, workspace


@dataclass
class AuthContext:
    user: User
    workspace: Workspace
    auth_mode: str


def _resolve_workspace_for_user(
    db: Session, user: User, requested_workspace_id: str | None
) -> Workspace:
    memberships = db.scalars(
        select(WorkspaceMember).where(WorkspaceMember.user_id == user.id)
    ).all()
    allowed_ids = {m.workspace_id for m in memberships}

    if requested_workspace_id:
        if requested_workspace_id not in allowed_ids:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied to requested workspace",
            )
        ws = db.get(Workspace, requested_workspace_id)
        if ws is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
        return ws

    if allowed_ids:
        first_ws = db.scalar(select(Workspace).where(Workspace.id.in_(allowed_ids)))
        if first_ws is not None:
            return first_ws

    # Provision a default workspace if user somehow has none
    ws = Workspace(name=f"{user.display_name} Lab", owner_id=user.id)
    db.add(ws)
    db.flush()
    db.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    db.add(InstitutionProfile(workspace_id=ws.id, access_mode="none"))
    db.commit()
    db.refresh(ws)
    return ws


def get_auth_context(
    request: Request,
    db: Session = Depends(get_db),
    authorization: str | None = Header(default=None),
    x_workspace_id: str | None = Header(default=None),
) -> AuthContext:
    settings: Settings = request.app.state.settings
    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()

    if token:
        payload = decode_access_token(token, settings.secret_key)
        user_id = str(payload.get("sub") or "")
        user = db.get(User, user_id)
        if user is None:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
        workspace = _resolve_workspace_for_user(db, user, x_workspace_id)
        return AuthContext(user=user, workspace=workspace, auth_mode=settings.auth_mode)

    if settings.auth_mode == "multi":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required in multi-user mode",
        )

    user, default_ws = ensure_local_single_user(db)
    workspace = (
        _resolve_workspace_for_user(db, user, x_workspace_id)
        if x_workspace_id
        else default_ws
    )
    return AuthContext(user=user, workspace=workspace, auth_mode=settings.auth_mode)
