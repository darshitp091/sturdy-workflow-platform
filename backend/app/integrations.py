import asyncio
from typing import Any
from urllib.parse import quote, urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.ai_credentials import credential_encryption_ready
from app.auth import AuthContext
from app.capabilities import build_node_capabilities
from app.config import get_settings
from app.supabase_client import supabase_request
from worker.runner import PROVIDER_OPERATIONS, validate_http_request_config

WORKFLOW_OPERATIONS: dict[str, list[dict[str, str]]] = {}
for _node_type, _operation in PROVIDER_OPERATIONS.items():
    WORKFLOW_OPERATIONS.setdefault(_operation["provider"], []).append({"type": _node_type, "title": _operation["title"]})


def restricted_egress_ready(settings: Any | None = None) -> bool:
    settings = settings or get_settings()
    return bool(
        settings.execution_egress_enabled
        and len(settings.egress_proxy_signing_key) >= 32
        and settings.nango_api_key
        and settings.execution_docker_network == "sturdy-jobs"
    )


def ai_node_execution_ready(settings: Any | None = None) -> bool:
    settings = settings or get_settings()
    return bool(
        settings.execution_egress_enabled
        and len(settings.egress_proxy_signing_key) >= 32
        and settings.execution_docker_network == "sturdy-jobs"
        and credential_encryption_ready(settings)
    )


def http_node_execution_ready(settings: Any | None = None) -> bool:
    settings = settings or get_settings()
    if not (
        settings.execution_egress_enabled
        and len(settings.egress_proxy_signing_key) >= 32
        and settings.execution_docker_network == "sturdy-jobs"
    ):
        return False
    allowed_hosts = getattr(settings, "http_request_allowed_hosts", [])
    if not isinstance(allowed_hosts, list) or not allowed_hosts:
        return False
    for host in allowed_hosts:
        try:
            validate_http_request_config({"host": host, "method": "GET", "path": "/"}, [host])
        except ValueError:
            return False
    return True


async def nango_request(
    method: str,
    path: str,
    *,
    params: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
) -> Any:
    settings = get_settings()
    if not settings.nango_api_key:
        raise HTTPException(
            status_code=503,
            detail="Nango is not configured. Set NANGO_API_KEY and add provider integrations to your Nango environment.",
        )

    try:
        async with httpx.AsyncClient(timeout=15, follow_redirects=False) as client:
            response = await client.request(
                method,
                f"{settings.nango_api_url.rstrip('/')}/{path.lstrip('/')}",
                headers={"Authorization": f"Bearer {settings.nango_api_key}", "Accept": "application/json"},
                params=params,
                json=payload,
            )
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="Nango did not respond in time.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="Nango is unavailable.") from error

    if response.status_code in {401, 403}:
        raise HTTPException(status_code=503, detail="The Nango API key is invalid or missing required permissions.")
    if response.status_code == 404:
        raise HTTPException(status_code=404, detail="The requested Nango record was not found.")
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Nango could not complete the request.")
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError as error:
        raise HTTPException(status_code=502, detail="Nango returned an invalid response.") from error


def _items(response: Any, key: str = "data") -> list[dict[str, Any]]:
    if isinstance(response, list):
        return [item for item in response if isinstance(item, dict)]
    if not isinstance(response, dict):
        return []
    value = response.get(key, response.get("data", []))
    if isinstance(value, dict):
        value = value.get(key, value.get("data", []))
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _integration_key(integration: dict[str, Any]) -> str | None:
    key = integration.get("unique_key") or integration.get("provider_config_key")
    return key if isinstance(key, str) and key else None


def _integration_enabled(integration: dict[str, Any]) -> bool:
    return not (
        integration.get("enabled") is False
        or integration.get("is_enabled") is False
        or integration.get("disabled") is True
    )


def _safe_nango_logo_url(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = urlsplit(value)
    except ValueError:
        return None
    if parsed.hostname != "app.nango.dev" or not parsed.path.startswith("/images/template-logos/"):
        return None
    if any(segment in {".", ".."} for segment in parsed.path.split("/")):
        return None
    return f"https://app.nango.dev{parsed.path}"


async def list_provider_catalog() -> list[dict[str, Any]]:
    settings = get_settings()
    execution_egress_enabled = restricted_egress_ready(settings)
    providers_response, integrations_response = await asyncio.gather(
        nango_request("GET", "/providers"),
        nango_request("GET", "/integrations"),
    )
    providers_by_slug: dict[str, dict[str, Any]] = {}
    for provider in _items(providers_response):
        slug = provider.get("name") or provider.get("provider")
        if isinstance(slug, str) and slug:
            providers_by_slug[slug.lower()] = provider

    integrations_by_provider: dict[str, list[dict[str, str]]] = {}
    integration_logos_by_provider: dict[str, list[Any]] = {}
    for integration in _items(integrations_response):
        provider = integration.get("provider")
        integration_key = _integration_key(integration)
        if not isinstance(provider, str) or not integration_key or not _integration_enabled(integration):
            continue
        provider_slug = provider.lower()
        integrations_by_provider.setdefault(provider_slug, []).append({
            "id": integration_key,
            "display_name": str(integration.get("display_name") or integration_key),
        })
        integration_logos_by_provider.setdefault(provider_slug, []).append(integration.get("logo"))

    providers = []
    for slug, configured_integrations in integrations_by_provider.items():
        provider = providers_by_slug.get(slug, {})
        registered_operations = WORKFLOW_OPERATIONS.get(slug, [])
        operations = registered_operations if execution_egress_enabled else []
        categories = provider.get("categories", [])
        logo_url = next((
            safe_logo
            for value in (
                *integration_logos_by_provider.get(slug, []),
                provider.get("logo_url"),
                provider.get("logo"),
            )
            if (safe_logo := _safe_nango_logo_url(value))
        ), None)
        providers.append({
            "provider": slug,
            "display_name": str(provider.get("display_name") or configured_integrations[0]["display_name"] or slug.replace("-", " ").title()),
            "categories": [value for value in categories if isinstance(value, str)] if isinstance(categories, list) else [],
            "auth_mode": str(provider.get("auth_mode") or "Unknown"),
            "logo_url": logo_url,
            "integrations": configured_integrations,
            "connectable": True,
            "workflow_ready": bool(operations),
            "registered_operations": registered_operations,
            "runnable_operations": operations,
        })
    return sorted(providers, key=lambda provider: provider["display_name"].casefold())


async def _get_workspace(access_token: str, workspace_id: UUID) -> dict[str, Any]:
    rows = await supabase_request(
        "rest/v1/workspaces",
        access_token,
        params={
            "select": "id,organization_id,name",
            "id": f"eq.{workspace_id}",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    return rows[0]


async def _get_workspace_role(context: AuthContext, organization_id: str) -> str:
    user_id = context.user.get("id")
    if not user_id:
        raise HTTPException(status_code=401, detail="The access token is invalid or expired.")
    memberships = await supabase_request(
        "rest/v1/organization_members",
        context.access_token,
        params={
            "select": "role",
            "organization_id": f"eq.{organization_id}",
            "user_id": f"eq.{user_id}",
            "limit": "1",
        },
    )
    if not memberships:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    return str(memberships[0].get("role", ""))


def _require_connection_admin(role: str) -> None:
    if role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only workspace owners and admins can manage connected accounts.")


async def list_workspace_connections(context: AuthContext, workspace_id: UUID) -> dict[str, Any]:
    workspace = await _get_workspace(context.access_token, workspace_id)
    role = await _get_workspace_role(context, str(workspace["organization_id"]))
    rows = await supabase_request(
        "rest/v1/connections",
        context.access_token,
        params={
            "select": "id,provider,nango_integration_id,created_at",
            "organization_id": f"eq.{workspace['organization_id']}",
            "order": "created_at.desc",
        },
    )
    return {
        "connections": rows,
        "can_manage": role in {"owner", "admin"},
    }


async def list_workspace_node_capabilities(context: AuthContext, workspace_id: UUID) -> dict[str, Any]:
    workspace = await _get_workspace(context.access_token, workspace_id)
    await _get_workspace_role(context, str(workspace["organization_id"]))
    connection_rows = await supabase_request(
        "rest/v1/connections",
        context.access_token,
        params={
            "select": "provider",
            "organization_id": f"eq.{workspace['organization_id']}",
        },
    )
    connected_providers = {
        str(row["provider"]).lower()
        for row in connection_rows
        if isinstance(row.get("provider"), str)
    }
    try:
        providers = await list_provider_catalog()
        catalog_available = True
    except HTTPException:
        providers = []
        catalog_available = False
    manifest = build_node_capabilities(
        providers,
        connected_providers,
        catalog_available=catalog_available,
        ai_nodes_ready=ai_node_execution_ready(),
        http_nodes_ready=http_node_execution_ready(),
    )
    manifest["approved_http_hosts"] = list(get_settings().http_request_allowed_hosts) if http_node_execution_ready() else []
    return manifest


async def _require_configured_integration(provider: str, integration_id: str) -> dict[str, Any]:
    integrations = _items(await nango_request("GET", "/integrations"))
    integration = next(
        (
            item for item in integrations
            if _integration_key(item) == integration_id and str(item.get("provider", "")).lower() == provider.lower()
        ),
        None,
    )
    if integration is None:
        raise HTTPException(status_code=404, detail="This provider integration is not configured in Nango.")
    return integration


async def create_connect_session(
    context: AuthContext,
    *,
    workspace_id: UUID,
    provider: str,
    integration_id: str,
) -> dict[str, Any]:
    workspace = await _get_workspace(context.access_token, workspace_id)
    role = await _get_workspace_role(context, str(workspace["organization_id"]))
    _require_connection_admin(role)
    await _require_configured_integration(provider, integration_id)

    user_id = str(context.user["id"])
    response = await nango_request(
        "POST",
        "/connect/sessions",
        payload={
            "allowed_integrations": [integration_id],
            "tags": {
                "end_user_id": user_id,
                "organization_id": str(workspace["organization_id"]),
                "workspace_id": str(workspace_id),
            },
        },
    )
    data = response.get("data") if isinstance(response, dict) else None
    token = data.get("token") if isinstance(data, dict) else None
    if not isinstance(token, str) or not token:
        raise HTTPException(status_code=502, detail="Nango did not return a Connect session.")
    return {"token": token, "expires_at": data.get("expires_at")}


def _connection_items(response: Any) -> list[dict[str, Any]]:
    if isinstance(response, dict):
        return _items(response, "connections")
    return _items(response)


async def complete_connection(
    context: AuthContext,
    *,
    workspace_id: UUID,
    provider: str,
    integration_id: str,
    connection_id: str,
) -> dict[str, Any]:
    workspace = await _get_workspace(context.access_token, workspace_id)
    organization_id = str(workspace["organization_id"])
    role = await _get_workspace_role(context, organization_id)
    _require_connection_admin(role)
    await _require_configured_integration(provider, integration_id)

    nango_connections = _connection_items(await nango_request(
        "GET",
        "/connections",
        params={"connectionId": connection_id, "limit": "100"},
    ))
    verified = next(
        (
            item for item in nango_connections
            if item.get("connection_id") == connection_id
            and item.get("provider_config_key") == integration_id
        ),
        None,
    )
    if verified is None or str(verified.get("provider", "")).lower() != provider.lower():
        raise HTTPException(status_code=404, detail="The completed Nango connection could not be verified.")
    tags = verified.get("tags")
    if not isinstance(tags, dict) or any(
        tags.get(key) != value
        for key, value in {
            "end_user_id": str(context.user["id"]),
            "organization_id": organization_id,
            "workspace_id": str(workspace_id),
        }.items()
    ):
        raise HTTPException(status_code=404, detail="The completed connection does not belong to this workspace.")

    result = await supabase_request(
        "rest/v1/connections",
        context.access_token,
        method="POST",
        params={
            "on_conflict": "organization_id,provider,nango_connection_id",
            "select": "id,provider,nango_integration_id,created_at",
        },
        payload={
            "organization_id": organization_id,
            "provider": provider,
            "nango_connection_id": connection_id,
            "nango_integration_id": integration_id,
            "created_by": str(context.user["id"]),
        },
        prefer="resolution=merge-duplicates,return=representation",
    )
    if not result:
        raise HTTPException(status_code=502, detail="The connected account could not be saved.")
    return result[0]


async def disconnect_connection(
    context: AuthContext,
    *,
    workspace_id: UUID,
    connection_record_id: UUID,
) -> None:
    workspace = await _get_workspace(context.access_token, workspace_id)
    organization_id = str(workspace["organization_id"])
    role = await _get_workspace_role(context, organization_id)
    _require_connection_admin(role)
    rows = await supabase_request(
        "rest/v1/connections",
        context.access_token,
        params={
            "select": "id,organization_id,nango_connection_id",
            "id": f"eq.{connection_record_id}",
            "organization_id": f"eq.{organization_id}",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="Connected account not found.")

    nango_connection_id = rows[0].get("nango_connection_id")
    if not isinstance(nango_connection_id, str) or not nango_connection_id:
        raise HTTPException(status_code=409, detail="This legacy connection is missing its Nango identifier and cannot be safely disconnected.")
    try:
        await nango_request("DELETE", f"/connections/{quote(nango_connection_id, safe='')}")
    except HTTPException as error:
        if error.status_code != 404:
            raise

    await supabase_request(
        "rest/v1/connections",
        context.access_token,
        method="DELETE",
        params={
            "id": f"eq.{connection_record_id}",
            "organization_id": f"eq.{organization_id}",
        },
        prefer="return=minimal",
    )