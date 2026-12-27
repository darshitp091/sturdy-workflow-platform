import asyncio
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

import app.router as router
import app.support as support
from app.auth import AuthContext
from app.schemas import WorkspaceCreate

ORGANIZATION_ID = UUID("2a3ce957-9e90-4438-a933-a52f6597e747")
WORKSPACE_ID = UUID("6f36b05c-13e1-4ad9-98a6-c56da00da233")
USER_ID = UUID("d01d9d35-4c44-4c89-9d6f-587a90335b0a")


def owner_context() -> AuthContext:
    return AuthContext(access_token="owner-token", user={"id": str(USER_ID)})


def test_workspace_creation_uses_plan_guarded_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> dict[str, object]:
        calls.append((path, kwargs))
        return {"status": "created", "workspace": {"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID), "name": "Automations"}}

    monkeypatch.setattr(router, "supabase_request", fake_supabase_request)
    result = asyncio.run(router.create_workspace(
        WorkspaceCreate(organization_id=ORGANIZATION_ID, name="Automations"),
        owner_context(),
    ))

    assert result["id"] == str(WORKSPACE_ID)
    assert calls == [(
        "rest/v1/rpc/create_workspace_with_plan_limit",
        {"method": "POST", "payload": {"p_organization_id": str(ORGANIZATION_ID), "p_name": "Automations"}},
    )]


def test_standard_workspace_limit_is_reported_without_direct_insert(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> dict[str, str]:
        assert path == "rest/v1/rpc/create_workspace_with_plan_limit"
        return {"status": "workspace_limit"}

    monkeypatch.setattr(router, "supabase_request", fake_supabase_request)

    with pytest.raises(HTTPException) as error:
        asyncio.run(router.create_workspace(
            WorkspaceCreate(organization_id=ORGANIZATION_ID, name="Extra"),
            owner_context(),
        ))

    assert error.value.status_code == 409
    assert "one workspace" in error.value.detail


def test_priority_support_tickets_are_sorted_ahead_of_normal_tickets(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_workspace_access(context: AuthContext, workspace_id: UUID) -> tuple[dict[str, str], str]:
        return {"id": str(workspace_id), "organization_id": str(ORGANIZATION_ID)}, "owner"

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, str]]:
        return [
            {"id": "normal", "priority": "normal", "last_message_at": "2026-12-26T12:00:00Z"},
            {"id": "pro", "priority": "high", "last_message_at": "2026-12-26T10:00:00Z"},
        ]

    monkeypatch.setattr(support, "_workspace_access", fake_workspace_access)
    monkeypatch.setattr(support, "supabase_request", fake_supabase_request)

    result = asyncio.run(support.list_support_tickets(owner_context(), WORKSPACE_ID))

    assert [ticket["id"] for ticket in result["tickets"]] == ["pro", "normal"]