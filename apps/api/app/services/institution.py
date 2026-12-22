"""Institutional access URL validation and safe redirect builder.

Non-negotiable rules:
- Never collect or store university usernames or passwords.
- Never bypass publisher paywalls or fetch copyrighted non-OA PDFs centrally.
- Allowlist strictly http:// and https:// URLs only.
- Warn explicitly against CARSI double-proxy (CARSI + VPN/EZproxy).
"""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import quote, urlparse

from app.models import InstitutionProfile

ALLOWED_SCHEMES = {"http", "https"}
CARSI_DOUBLE_PROXY_WARNING = (
    "使用 CARSI（Shibboleth 联合认证）时请关闭校园 VPN 与 EZproxy，"
    "避免双重代理导致身份认证失败或触发出版商风控。"
)


def validate_http_url(url: str | None, field_name: str = "URL") -> str | None:
    if url is None:
        return None
    cleaned = url.strip()
    if not cleaned:
        return None
    if any(ch.isspace() for ch in cleaned):
        raise ValueError(f"{field_name} must not contain whitespace")
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES or not parsed.netloc:
        raise ValueError(f"{field_name} must use http:// or https:// with a valid host")
    return cleaned


def validate_ezproxy_template(template: str | None) -> str | None:
    if template is None:
        return None
    cleaned = template.strip()
    if not cleaned:
        return None
    if "{url}" not in cleaned:
        raise ValueError("ezproxy_template must contain the {url} placeholder")
    if any(ch.isspace() for ch in cleaned):
        raise ValueError("ezproxy_template must not contain whitespace")
    probe = cleaned.replace("{url}", "https://doi.org/10.1000/test")
    parsed = urlparse(probe)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES or not parsed.netloc:
        raise ValueError("ezproxy_template must resolve to a valid http:// or https:// URL")
    return cleaned


def collect_profile_warnings(
    access_mode: str,
    ezproxy_template: str | None,
    vpn_portal_url: str | None,
) -> list[str]:
    warnings: list[str] = []
    if access_mode == "carsi":
        warnings.append(CARSI_DOUBLE_PROXY_WARNING)
        if ezproxy_template or vpn_portal_url:
            warnings.append(
                "检测到当前工作区同时填写了 VPN 或 EZproxy 地址，CARSI 模式下不会叠加代理转发。"
            )
    return warnings


@dataclass
class ResolvedAccess:
    access_mode: str
    resolved_url: str | None
    action_label: str
    guidance: str
    warnings: list[str]


def build_institutional_access(
    profile: InstitutionProfile | None,
    target_url: str | None,
    doi: str | None = None,
) -> ResolvedAccess:
    canonical_target = target_url
    if not canonical_target and doi:
        canonical_target = f"https://doi.org/{doi.strip()}"

    if canonical_target:
        canonical_target = validate_http_url(canonical_target, "target_url")

    mode = profile.access_mode if profile else "none"
    ezproxy_tpl = profile.ezproxy_template if profile else None
    vpn_url = profile.vpn_portal_url if profile else None
    carsi_hint = profile.carsi_idp_hint if profile else None
    inst_name = profile.institution_name if profile else None
    warnings = collect_profile_warnings(mode, ezproxy_tpl, vpn_url)

    if mode == "ezproxy" and ezproxy_tpl and canonical_target:
        validated_tpl = validate_ezproxy_template(ezproxy_tpl)
        assert validated_tpl is not None
        # If {url} appears inside a query parameter value, safely encode it; otherwise keep clean URL
        if "={url}" in validated_tpl or "?url={url}" in validated_tpl or "&url={url}" in validated_tpl:
            encoded = quote(canonical_target, safe=":/?&=%#")
            resolved = validated_tpl.replace("{url}", encoded)
        else:
            resolved = validated_tpl.replace("{url}", canonical_target)
        validate_http_url(resolved, "resolved_url")
        return ResolvedAccess(
            access_mode="ezproxy",
            resolved_url=resolved,
            action_label="EZproxy 访问",
            guidance="将通过本校图书馆 EZproxy 链接打开出版商原文页面（不经 PlantLab 服务器中转）。",
            warnings=warnings,
        )

    if mode == "carsi":
        idp_label = carsi_hint or inst_name or "所属高校"
        return ResolvedAccess(
            access_mode="carsi",
            resolved_url=canonical_target,
            action_label="CARSI 机构登录",
            guidance=f"前往出版商原文页，点击 Institutional Login / Shibboleth 并选择「{idp_label}」完成 CARSI 登录。",
            warnings=warnings,
        )

    if mode == "vpn":
        return ResolvedAccess(
            access_mode="vpn",
            resolved_url=canonical_target or vpn_url,
            action_label="校园 VPN 访问",
            guidance=(
                f"请先在本地连接校园 VPN（入口：{vpn_url}），再打开出版商原文链接。"
                if vpn_url
                else "请先在本地连接校园 VPN，再打开出版商原文链接。"
            ),
            warnings=warnings,
        )

    if mode == "zotero":
        return ResolvedAccess(
            access_mode="zotero",
            resolved_url=canonical_target,
            action_label="出版商页 / Zotero 保存",
            guidance=(
                f"打开出版商原文页并使用浏览器 Zotero Connector 通过 DOI ({doi}) 保存与定位全文。"
                if doi
                else "打开出版商原文页并使用浏览器 Zotero Connector 保存条目。"
            ),
            warnings=warnings,
        )

    return ResolvedAccess(
        access_mode="none",
        resolved_url=canonical_target,
        action_label="查看出版商页",
        guidance="可在「设置」中配置高校 CARSI / EZproxy / VPN 引导方式以快速跳转。",
        warnings=warnings,
    )
