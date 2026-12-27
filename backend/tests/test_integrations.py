import asyncio
from types import SimpleNamespace
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi import HTTPException

import app.integrations as integrations
from app.auth import AuthContext
from app.main import app

USER_ID = UUID("d01d9d35-4c44-4c89-9d6f-587a90335b0a")
WORKSPACE_ID = UUID("6f36b05c-13e1-4ad9-98a6-c56da00da233")
ORGANIZATION_ID = UUID("2a3ce957-9e90-4438-a933-a52f6597e747")
INTEGRATION_ID = "slack-workspace"


def admin_context() -> AuthContext:
    return AuthContext(access_token="user-access-token", user={"id": str(USER_ID)})


def test_catalog_separates_available_connectable_and_workflow_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(integrations, "get_settings", lambda: SimpleNamespace(
        execution_egress_enabled=False,
        egress_proxy_signing_key="",
        nango_api_key="nango-api-key",
        execution_docker_network="",
    ))

    async def fake_nango_request(method: str, path: str, **kwargs: object) -> dict[str, object]:
        if path == "/providers":
            return {"data": [
                {
                    "name": "slack",
                    "display_name": "Slack",
                    "categories": ["communication"],
                    "auth_mode": "OAUTH2",
                    "logo_url": "https://app.nango.dev/images/template-logos/slack.svg",
                },
                {"name": "notion", "display_name": "Notion", "categories": ["productivity"], "auth_mode": "OAUTH2"},
            ]}
        return {"data": [
            {
                "unique_key": INTEGRATION_ID,
                "display_name": "Sturdy Slack",
                "provider": "slack",
                "logo": "http://localhost:3003/images/template-logos/slack.svg",
            },
            {"unique_key": "disabled-notion", "provider": "notion", "enabled": False},
        ]}

    monkeypatch.setattr(integrations, "nango_request", fake_nango_request)
    catalog = asyncio.run(integrations.list_provider_catalog())
    providers = {provider["provider"]: provider for provider in catalog}
    assert set(providers) == {"slack"}, "The workspace catalog must exclude unconfigured and disabled providers."
    slack = providers["slack"]

    assert slack["connectable"] is True
    assert slack["workflow_ready"] is False
    assert slack["runnable_operations"] == []
    assert slack["integrations"] == [{"id": INTEGRATION_ID, "display_name": "Sturdy Slack"}]
    assert slack["logo_url"] == "https://app.nango.dev/images/template-logos/slack.svg"


def test_catalog_advertises_tested_operations_only_when_egress_is_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(integrations, "get_settings", lambda: SimpleNamespace(
        execution_egress_enabled=True,
        egress_proxy_signing_key="a" * 40,
        nango_api_key="nango-api-key",
        execution_docker_network="sturdy-jobs",
    ))

    async def fake_nango_request(method: str, path: str, **kwargs: object) -> dict[str, object]:
        if path == "/providers":
            return {"data": [
                {"name": "google-mail", "display_name": "Gmail", "categories": ["communication"]},
                {"name": "google-calendar", "display_name": "Google Calendar", "categories": ["productivity"]},
                {"name": "google-sheet", "display_name": "Google Sheets", "categories": ["productivity"]},
                {"name": "notion", "display_name": "Notion", "categories": ["productivity"]},
                {"name": "airtable", "display_name": "Airtable", "categories": ["productivity"]},
                {"name": "telegram", "display_name": "Telegram", "categories": ["communication"]},
                {"name": "discord", "display_name": "Discord", "categories": ["communication"]},
                {"name": "stripe", "display_name": "Stripe", "categories": ["finance"]},
                {"name": "supabase", "display_name": "Supabase", "categories": ["database"]},
                {"name": "slack", "display_name": "Slack", "categories": ["communication"]},
            ]}
        return {"data": [
            {"unique_key": "gmail-sturdy", "provider": "google-mail"},
            {"unique_key": "google-calendar-sturdy", "provider": "google-calendar"},
            {"unique_key": "google-sheets-sturdy", "provider": "google-sheet"},
            {"unique_key": "notion-sturdy", "provider": "notion"},
            {"unique_key": "airtable-sturdy", "provider": "airtable"},
            {"unique_key": "telegram-sturdy", "provider": "telegram"},
            {"unique_key": "discord-sturdy", "provider": "discord"},
            {"unique_key": "stripe-sturdy", "provider": "stripe"},
            {"unique_key": "supabase-sturdy", "provider": "supabase"},
            {"unique_key": "slack-sturdy", "provider": "slack"},
        ]}

    monkeypatch.setattr(integrations, "nango_request", fake_nango_request)
    catalog = asyncio.run(integrations.list_provider_catalog())
    providers = {provider["provider"]: provider for provider in catalog}

    assert providers["google-mail"]["workflow_ready"] is True
    assert providers["google-mail"]["runnable_operations"] == [{
        "type": "action.gmail.send_email", "title": "Send email"
    }]
    assert providers["google-calendar"]["workflow_ready"] is True
    assert providers["google-calendar"]["runnable_operations"] == [{
        "type": "action.google_calendar.create_event", "title": "Create event"
    }]
    assert providers["notion"]["workflow_ready"] is True
    assert providers["notion"]["runnable_operations"] == [{
        "type": "action.notion.create_page", "title": "Create page"
    }]
    assert providers["airtable"]["workflow_ready"] is True
    assert providers["airtable"]["runnable_operations"] == [{
        "type": "action.airtable.create_record", "title": "Create record"
    }]
    assert providers["telegram"]["workflow_ready"] is True
    assert providers["telegram"]["runnable_operations"] == [{
        "type": "action.telegram.send_message", "title": "Send message"
    }]
    assert providers["discord"]["workflow_ready"] is True
    assert providers["discord"]["runnable_operations"] == [{
        "type": "action.discord.send_message", "title": "Send channel message"
    }]
    assert providers["stripe"]["workflow_ready"] is True
    assert providers["stripe"]["runnable_operations"] == [
        {"type": "action.stripe.create_customer", "title": "Create customer"},
        {"type": "action.stripe.create_payment_link", "title": "Create payment link"},
    ]
    assert providers["supabase"]["workflow_ready"] is True
    assert providers["supabase"]["runnable_operations"] == [
        {"type": "action.supabase.insert_row", "title": "Insert row"},
        {"type": "action.supabase.read_rows", "title": "Read rows"},
    ]
    assert providers["google-sheet"]["workflow_ready"] is True
    assert providers["google-sheet"]["runnable_operations"] == [
        {"type": "action.google_sheets.append_row", "title": "Append row"},
        {"type": "action.google_sheets.read_rows", "title": "Read rows"},
    ]
    assert providers["slack"]["workflow_ready"] is True
    assert providers["slack"]["runnable_operations"] == [{
        "type": "action.slack.send_message", "title": "Send message"
    }]


def test_nango_api_fails_closed_without_a_server_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(integrations, "get_settings", lambda: SimpleNamespace(nango_api_key="", nango_api_url="https://api.nango.dev"))

    with pytest.raises(HTTPException) as error:
        asyncio.run(integrations.nango_request("GET", "/providers"))

    assert error.value.status_code == 503
    assert "NANGO_API_KEY" in error.value.detail


def test_connect_session_is_scoped_and_limits_the_allowed_integration(monkeypatch: pytest.MonkeyPatch) -> None:
    supabase_calls: list[tuple[str, dict[str, str] | None]] = []
    nango_calls: list[tuple[str, str, dict[str, object]]] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        params = kwargs.get("params")
        supabase_calls.append((path, params if isinstance(params, dict) else None))
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Sturdy"}]
        if path == "rest/v1/organization_members":
            return [{"role": "admin"}]
        raise AssertionError(f"Unexpected Supabase request: {path}")

    async def fake_nango_request(method: str, path: str, **kwargs: object) -> dict[str, object]:
        nango_calls.append((method, path, kwargs))
        if path == "/integrations":
            return {"data": [{"unique_key": INTEGRATION_ID, "provider": "slack"}]}
        return {"data": {"token": "short-lived-session", "expires_at": "2026-12-10T12:30:00Z"}}

    monkeypatch.setattr(integrations, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(integrations, "nango_request", fake_nango_request)
    session = asyncio.run(integrations.create_connect_session(
        admin_context(),
        workspace_id=WORKSPACE_ID,
        provider="slack",
        integration_id=INTEGRATION_ID,
    ))

    create_call = nango_calls[-1]
    assert session["token"] == "short-lived-session"
    assert create_call[:2] == ("POST", "/connect/sessions")
    assert create_call[2]["payload"] == {
        "allowed_integrations": [INTEGRATION_ID],
        "tags": {
            "end_user_id": str(USER_ID),
            "organization_id": str(ORGANIZATION_ID),
            "workspace_id": str(WORKSPACE_ID),
        },
    }
    assert all(call[1].get("organization_id") == f"eq.{ORGANIZATION_ID}" for call in supabase_calls if call[0] == "rest/v1/organization_members")


def test_members_cannot_start_connection_sessions(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Sturdy"}]
        return [{"role": "member"}]

    nango_calls: list[str] = []

    async def fake_nango_request(method: str, path: str, **kwargs: object) -> dict[str, object]:
        nango_calls.append(path)
        return {"data": []}

    monkeypatch.setattr(integrations, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(integrations, "nango_request", fake_nango_request)

    with pytest.raises(HTTPException) as error:
        asyncio.run(integrations.create_connect_session(
            admin_context(), workspace_id=WORKSPACE_ID, provider="slack", integration_id=INTEGRATION_ID
        ))

    assert error.value.status_code == 403
    assert nango_calls == []


def test_completed_connection_must_match_user_workspace_and_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    writes: list[dict[str, object]] = []
    tags = {
        "end_user_id": str(USER_ID),
        "organization_id": str(ORGANIZATION_ID),
        "workspace_id": str(WORKSPACE_ID),
    }

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Sturdy"}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/connections" and kwargs.get("method") == "POST":
            writes.append(kwargs)
            return [{"id": str(uuid4()), "provider": "slack", "nango_integration_id": INTEGRATION_ID, "created_at": "2026-12-10T12:00:00Z"}]
        raise AssertionError(f"Unexpected Supabase request: {path}")

    async def fake_nango_request(method: str, path: str, **kwargs: object) -> dict[str, object]:
        if path == "/integrations":
            return {"data": [{"unique_key": INTEGRATION_ID, "provider": "slack"}]}
        return {"connections": [{
            "connection_id": "nango-connection-1",
            "provider_config_key": INTEGRATION_ID,
            "provider": "slack",
            "tags": tags,
            "credentials": {"access_token": "must-not-be-persisted-or-returned"},
        }]}

    monkeypatch.setattr(integrations, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(integrations, "nango_request", fake_nango_request)
    result = asyncio.run(integrations.complete_connection(
        admin_context(),
        workspace_id=WORKSPACE_ID,
        provider="slack",
        integration_id=INTEGRATION_ID,
        connection_id="nango-connection-1",
    ))

    assert result["nango_integration_id"] == INTEGRATION_ID
    assert "nango_connection_id" not in result
    assert "credentials" not in result
    assert writes[0]["payload"]["nango_connection_id"] == "nango-connection-1"
    assert "must-not-be-persisted-or-returned" not in str(writes[0]["payload"])


def test_connection_from_another_organization_is_not_saved(monkeypatch: pytest.MonkeyPatch) -> None:
    writes: list[str] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Sturdy"}]
        if path == "rest/v1/organization_members":
            return [{"role": "admin"}]
        if path == "rest/v1/connections":
            writes.append(path)
        raise AssertionError(f"Unexpected Supabase request: {path}")

    async def fake_nango_request(method: str, path: str, **kwargs: object) -> dict[str, object]:
        if path == "/integrations":
            return {"data": [{"unique_key": INTEGRATION_ID, "provider": "slack"}]}
        return {"connections": [{
            "connection_id": "nango-connection-1",
            "provider_config_key": INTEGRATION_ID,
            "provider": "slack",
            "tags": {
                "end_user_id": str(USER_ID),
                "organization_id": str(uuid4()),
                "workspace_id": str(WORKSPACE_ID),
            },
        }]}

    monkeypatch.setattr(integrations, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(integrations, "nango_request", fake_nango_request)

    with pytest.raises(HTTPException) as error:
        asyncio.run(integrations.complete_connection(
            admin_context(),
            workspace_id=WORKSPACE_ID,
            provider="slack",
            integration_id=INTEGRATION_ID,
            connection_id="nango-connection-1",
        ))

    assert error.value.status_code == 404
    assert writes == []


def test_disconnect_deletes_nango_connection_before_local_record(monkeypatch: pytest.MonkeyPatch) -> None:
    record_id = uuid4()
    sequence: list[str] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]] | None:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Sturdy"}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/connections" and kwargs.get("method") != "DELETE":
            return [{"id": str(record_id), "organization_id": str(ORGANIZATION_ID), "nango_connection_id": "nango:connection"}]
        if path == "rest/v1/connections" and kwargs.get("method") == "DELETE":
            sequence.append("supabase")
            return None
        raise AssertionError(f"Unexpected Supabase request: {path}")

    async def fake_nango_request(method: str, path: str, **kwargs: object) -> dict[str, object]:
        sequence.append(f"nango:{method}:{path}")
        return {"success": True}

    monkeypatch.setattr(integrations, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(integrations, "nango_request", fake_nango_request)
    asyncio.run(integrations.disconnect_connection(
        admin_context(), workspace_id=WORKSPACE_ID, connection_record_id=record_id
    ))

    assert sequence == ["nango:DELETE:/connections/nango%3Aconnection", "supabase"]


def test_integration_catalog_route_requires_authentication() -> None:
    async def request_catalog() -> httpx.Response:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            return await client.get("/integrations/catalog")

    response = asyncio.run(request_catalog())

    assert response.status_code == 401