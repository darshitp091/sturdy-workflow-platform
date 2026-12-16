import asyncio
import hashlib
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

import app.auth as auth
import app.router as router
from app.auth import AuthContext, ApiKeyContext
from app.schemas import APIKeyCreate

USER_ID = UUID("d01d9d35-4c44-4c89-9d6f-587a90335b0a")
ORGANIZATION_ID = UUID("2a3ce957-9e90-4438-a933-a52f6597e747")


def owner_context() -> AuthContext:
    return AuthContext(access_token="owner-token", user={"id": str(USER_ID), "email": "owner@example.com"})


def test_api_key_auth_hashes_secret_and_refreshes_last_used(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "sturdy_live_" + "x" * 40
    requests: list[tuple[str, dict[str, object]]] = []

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        requests.append((path, kwargs))
        if kwargs.get("method") == "PATCH":
            return None
        return [{"id": str(uuid4()), "organization_id": str(ORGANIZATION_ID), "last_used_at": None}]

    monkeypatch.setattr(auth, "admin_supabase_request", fake_admin_request)
    context = asyncio.run(auth.require_api_key(token))

    assert context.organization_id == ORGANIZATION_ID
    assert requests[0][1]["params"]["key_hash"] == f"eq.{hashlib.sha256(token.encode()).hexdigest()}"
    assert requests[0][1]["params"]["key_hash"] != f"eq.{token}"
    assert requests[1][1]["payload"]["last_used_at"]


def test_api_key_auth_rejects_bad_or_revoked_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_admin_request(path: str, **kwargs: object) -> list[object]:
        return []

    monkeypatch.setattr(auth, "admin_supabase_request", fake_admin_request)
    with pytest.raises(HTTPException) as malformed:
        asyncio.run(auth.require_api_key("not-a-sturdy-key"))
    assert malformed.value.status_code == 401

    with pytest.raises(HTTPException) as revoked:
        asyncio.run(auth.require_api_key("sturdy_live_" + "x" * 40))
    assert revoked.value.status_code == 401


def test_owner_can_create_one_time_api_key_without_storing_plaintext(monkeypatch: pytest.MonkeyPatch) -> None:
    requests: list[tuple[str, dict[str, object]]] = []

    async def fake_role(context: AuthContext, organization_id: UUID) -> str:
        return "owner"

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        requests.append((path, kwargs))
        if path == "rest/v1/api_keys" and kwargs.get("method") == "POST":
            payload = kwargs["payload"]
            assert isinstance(payload, dict)
            return [{
                "id": str(uuid4()),
                "name": payload["name"],
                "key_prefix": payload["key_prefix"],
                "key_suffix": payload["key_suffix"],
                "created_at": "2026-12-15T00:00:00Z",
                "last_used_at": None,
            }]
        return []

    monkeypatch.setattr(router, "_organization_role", fake_role)
    monkeypatch.setattr(router, "admin_supabase_request", fake_admin_request)
    created = asyncio.run(router.create_organization_api_key(ORGANIZATION_ID, APIKeyCreate(name="Reporting"), owner_context()))

    assert created["key"].startswith("sturdy_live_")
    key_insert = next(kwargs["payload"] for path, kwargs in requests if path == "rest/v1/api_keys" and kwargs.get("method") == "POST")
    assert key_insert["key_hash"] == hashlib.sha256(created["key"].encode()).hexdigest()
    assert "key" not in key_insert
    assert any(path == "rest/v1/audit_logs" and kwargs["payload"]["action"] == "api_key.created" for path, kwargs in requests)


def test_api_key_workflow_listing_is_scoped_to_its_organization(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}

    async def fake_admin_request(path: str, **kwargs: object) -> list[dict[str, str]]:
        observed["path"] = path
        observed.update(kwargs)
        return []

    monkeypatch.setattr(router, "admin_supabase_request", fake_admin_request)
    result = asyncio.run(router.list_api_key_workflows(ApiKeyContext(organization_id=ORGANIZATION_ID, key_id=uuid4())))

    assert result == []
    assert observed["params"]["organization_id"] == f"eq.{ORGANIZATION_ID}"
    assert "definition" not in observed["params"]["select"]