import asyncio
from uuid import UUID

import pytest
from fastapi import HTTPException

import app.router as router
from app.auth import AuthContext
from app.schemas import OrganizationInvitationCreate

ORGANIZATION_ID = UUID("2a3ce957-9e90-4438-a933-a52f6597e747")
USER_ID = UUID("d01d9d35-4c44-4c89-9d6f-587a90335b0a")
INVITATION_ID = UUID("51ff7d42-6088-47fa-8b10-a91e6cc183da")


def owner_context() -> AuthContext:
    return AuthContext(access_token="owner-token", user={"id": str(USER_ID), "email": "owner@example.com"})


def test_owner_invitation_sends_auth_invite_and_returns_delivery_state(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[tuple[str, dict[str, object]]] = []

    async def fake_role(context: AuthContext, organization_id: UUID) -> str:
        assert organization_id == ORGANIZATION_ID
        return "owner"

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        requests.append((path, kwargs))
        if path == "rest/v1/rpc/create_organization_invitation_with_plan_limit":
            return {"status": "created", "invitation": {
                "id": str(INVITATION_ID),
                "organization_id": str(ORGANIZATION_ID),
                "email": "teammate@example.com",
                "role": "viewer",
                "created_at": "2026-12-16T00:00:00Z",
                "expires_at": "2026-12-23T00:00:00Z",
            }}
        if path == "auth/v1/invite":
            return {"id": str(USER_ID)}
        return []

    monkeypatch.setattr(router, "_organization_role", fake_role)
    monkeypatch.setattr(router, "admin_supabase_request", fake_admin_request)

    result = asyncio.run(router.invite_organization_member(
        ORGANIZATION_ID,
        OrganizationInvitationCreate(email=" Teammate@Example.com ", role="viewer"),
        owner_context(),
    ))

    assert result == {"id": str(INVITATION_ID), "email": "teammate@example.com", "role": "viewer", "status": "sent"}
    invitation_reservation = next(
        kwargs["payload"]
        for path, kwargs in requests
        if path == "rest/v1/rpc/create_organization_invitation_with_plan_limit"
    )
    assert invitation_reservation["p_organization_id"] == str(ORGANIZATION_ID)
    assert invitation_reservation["p_invited_by"] == str(USER_ID)
    assert invitation_reservation["p_role"] == "viewer"
    assert ("auth/v1/invite", {"method": "POST", "payload": {"email": "teammate@example.com"}}) in requests


def test_non_admin_cannot_create_an_invitation(monkeypatch: pytest.MonkeyPatch) -> None:
    admin_calls: list[str] = []

    async def fake_role(context: AuthContext, organization_id: UUID) -> str:
        return "member"

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        admin_calls.append(path)
        return []

    monkeypatch.setattr(router, "_organization_role", fake_role)
    monkeypatch.setattr(router, "admin_supabase_request", fake_admin_request)

    with pytest.raises(HTTPException) as error:
        asyncio.run(router.invite_organization_member(
            ORGANIZATION_ID,
            OrganizationInvitationCreate(email="teammate@example.com"),
            owner_context(),
        ))

    assert error.value.status_code == 403
    assert admin_calls == []


def test_failed_invitation_delivery_removes_pending_invitation(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, dict[str, object]]] = []

    async def fake_role(context: AuthContext, organization_id: UUID) -> str:
        return "admin"

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        calls.append((path, kwargs))
        if path == "rest/v1/rpc/create_organization_invitation_with_plan_limit":
            return {"status": "created", "invitation": {"id": str(INVITATION_ID), "email": "teammate@example.com", "role": "member"}}
        if path == "auth/v1/invite":
            raise HTTPException(status_code=429, detail="Auth email rate limit")
        return []

    monkeypatch.setattr(router, "_organization_role", fake_role)
    monkeypatch.setattr(router, "admin_supabase_request", fake_admin_request)

    with pytest.raises(HTTPException) as error:
        asyncio.run(router.invite_organization_member(
            ORGANIZATION_ID,
            OrganizationInvitationCreate(email="teammate@example.com"),
            owner_context(),
        ))

    assert error.value.status_code == 502
    assert any(
        path == "rest/v1/organization_invitations"
        and kwargs.get("method") == "DELETE"
        and kwargs.get("params", {}).get("id") == f"eq.{INVITATION_ID}"
        for path, kwargs in calls
    )


def test_standard_seat_limit_blocks_invite_before_sending_email(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    async def fake_role(context: AuthContext, organization_id: UUID) -> str:
        return "owner"

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        calls.append(path)
        if path == "rest/v1/rpc/create_organization_invitation_with_plan_limit":
            return {"status": "seat_limit"}
        return []

    monkeypatch.setattr(router, "_organization_role", fake_role)
    monkeypatch.setattr(router, "admin_supabase_request", fake_admin_request)

    with pytest.raises(HTTPException) as error:
        asyncio.run(router.invite_organization_member(
            ORGANIZATION_ID,
            OrganizationInvitationCreate(email="teammate@example.com"),
            owner_context(),
        ))

    assert error.value.status_code == 409
    assert "three total seats" in error.value.detail
    assert "auth/v1/invite" not in calls