"""Institution access configuration and safe URL resolver endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.auth import AuthContext, ensure_default_institution_profile, get_auth_context
from app.db import get_db
from app.models import InstitutionProfile
from app.schemas import (
    InstitutionProfileIn,
    InstitutionProfileOut,
    InstitutionResolveRequest,
    InstitutionResolveResponse,
)
from app.services.institution import (
    build_institutional_access,
    collect_profile_warnings,
    validate_ezproxy_template,
    validate_http_url,
)

router = APIRouter(prefix="/api/institution", tags=["institution"])


def _profile_out(profile: InstitutionProfile) -> InstitutionProfileOut:
    warnings = collect_profile_warnings(
        profile.access_mode, profile.ezproxy_template, profile.vpn_portal_url
    )
    return InstitutionProfileOut(
        id=profile.id,
        workspace_id=profile.workspace_id,
        access_mode=profile.access_mode,  # type: ignore[arg-type]
        institution_name=profile.institution_name,
        ezproxy_template=profile.ezproxy_template,
        vpn_portal_url=profile.vpn_portal_url,
        carsi_idp_hint=profile.carsi_idp_hint,
        zotero_enabled=profile.zotero_enabled,
        updated_at=profile.updated_at,
        warnings=warnings,
    )


@router.get("", response_model=InstitutionProfileOut)
def get_institution_profile(
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> InstitutionProfileOut:
    profile = ensure_default_institution_profile(db, ctx.workspace.id)
    return _profile_out(profile)


@router.put("", response_model=InstitutionProfileOut)
def update_institution_profile(
    payload: InstitutionProfileIn,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> InstitutionProfileOut:
    try:
        ezproxy_template = validate_ezproxy_template(payload.ezproxy_template)
        vpn_portal_url = validate_http_url(payload.vpn_portal_url, "vpn_portal_url")
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    if payload.access_mode == "ezproxy" and not ezproxy_template:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="ezproxy_template with {url} placeholder is required when access_mode is ezproxy",
        )

    profile = ensure_default_institution_profile(db, ctx.workspace.id)
    profile.access_mode = payload.access_mode
    profile.institution_name = payload.institution_name.strip() if payload.institution_name else None
    profile.ezproxy_template = ezproxy_template
    profile.vpn_portal_url = vpn_portal_url
    profile.carsi_idp_hint = payload.carsi_idp_hint.strip() if payload.carsi_idp_hint else None
    profile.zotero_enabled = payload.zotero_enabled

    db.commit()
    db.refresh(profile)
    return _profile_out(profile)


@router.post("/resolve", response_model=InstitutionResolveResponse)
def resolve_institution_url(
    payload: InstitutionResolveRequest,
    ctx: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> InstitutionResolveResponse:
    profile = ensure_default_institution_profile(db, ctx.workspace.id)
    try:
        resolved = build_institutional_access(profile, payload.target_url, payload.doi)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)
        ) from exc

    return InstitutionResolveResponse(
        access_mode=resolved.access_mode,  # type: ignore[arg-type]
        resolved_url=resolved.resolved_url,
        action_label=resolved.action_label,
        guidance=resolved.guidance,
        warnings=resolved.warnings,
    )
