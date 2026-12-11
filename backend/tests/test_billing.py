import asyncio
import hashlib
import hmac
import json
import time
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

import app.billing as billing
from app.auth import AuthContext

USER_ID = UUID("d01d9d35-4c44-4c89-9d6f-587a90335b0a")
WORKSPACE_ID = UUID("6f36b05c-13e1-4ad9-98a6-c56da00da233")
ORGANIZATION_ID = UUID("2a3ce957-9e90-4438-a933-a52f6597e747")
WEBHOOK_SECRET = "pdl_ntfset_test-webhook-secret"
STANDARD_PRICE_ID = "pri_" + "a" * 26
PRO_PRICE_ID = "pri_" + "b" * 26


def admin_context() -> AuthContext:
    return AuthContext(access_token="user-access-token", user={"id": str(USER_ID)})


def sandbox_settings(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "paddle_environment": "sandbox",
        "paddle_api_url": billing.PADDLE_SANDBOX_URL,
        "paddle_api_key": "pdl_sdbx_apikey_test-value",
        "paddle_webhook_secret": WEBHOOK_SECRET,
        "paddle_standard_price_id": STANDARD_PRICE_ID,
        "paddle_pro_price_id": PRO_PRICE_ID,
        "supabase_url": "https://supabase.test",
        "supabase_service_role_key": "service-role-test",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def test_paddle_signature_verification_accepts_raw_body_and_rejects_replay_or_forgery() -> None:
    raw_body = b'{"event_id":"evt_test","event_type":"subscription.created"}'
    timestamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_SECRET.encode(), timestamp.encode() + b":" + raw_body, hashlib.sha256).hexdigest()
    signature = f"ts={timestamp};h1={digest}"

    billing.verify_paddle_signature(raw_body, signature, WEBHOOK_SECRET)
    with pytest.raises(HTTPException) as forged:
        billing.verify_paddle_signature(raw_body + b" ", signature, WEBHOOK_SECRET)
    assert forged.value.status_code == 401
    with pytest.raises(HTTPException) as expired:
        billing.verify_paddle_signature(raw_body, signature, WEBHOOK_SECRET, now=int(timestamp) + 301)
    assert expired.value.status_code == 401


def test_checkout_requires_owner_and_creates_only_a_sandbox_transaction(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    supabase_calls: list[str] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        supabase_calls.append(path)
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        return [{"id": str(ORGANIZATION_ID), "name": "Sturdy", "plan": "trial", "trial_ends_at": "2026-12-20T00:00:00Z", "billing_provider": None}]

    paddle_calls: list[tuple[str, dict[str, object]]] = []

    async def fake_paddle_request(path: str, payload: dict[str, object]) -> dict[str, object]:
        paddle_calls.append((path, payload))
        return {"id": "txn_sandbox_test"}

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fake_paddle_request)
    result = asyncio.run(billing.create_sandbox_checkout(
        admin_context(), workspace_id=WORKSPACE_ID, plan="pro"
    ))

    assert result == {"transaction_id": "txn_sandbox_test"}
    assert paddle_calls[0][0] == "/transactions"
    assert paddle_calls[0][1] == {
        "items": [{"price_id": PRO_PRICE_ID, "quantity": 1}],
        "collection_mode": "automatic",
        "custom_data": {"sturdy_organization_id": str(ORGANIZATION_ID), "sturdy_plan": "pro"},
    }
    assert supabase_calls == ["rest/v1/workspaces", "rest/v1/organization_members", "rest/v1/organizations"]


def test_non_admin_and_non_sandbox_checkout_are_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        raise AssertionError(f"Unexpected request: {path}")

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    with pytest.raises(HTTPException) as unauthorized:
        asyncio.run(billing.create_sandbox_checkout(admin_context(), workspace_id=WORKSPACE_ID, plan="standard"))
    assert unauthorized.value.status_code == 403

    async def owner_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "admin"}]
        return [{"id": str(ORGANIZATION_ID), "name": "Sturdy", "plan": "trial", "trial_ends_at": "2026-12-20T00:00:00Z", "billing_provider": None}]

    monkeypatch.setattr(billing, "supabase_request", owner_request)
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings(
        paddle_environment="live",
        paddle_api_url="https://api.paddle.com",
        paddle_api_key="pdl_live_apikey_live-value",
    ))
    with pytest.raises(HTTPException) as live_blocked:
        asyncio.run(billing.create_sandbox_checkout(admin_context(), workspace_id=WORKSPACE_ID, plan="standard"))
    assert live_blocked.value.status_code == 503
    assert "Only Paddle sandbox" in live_blocked.value.detail


def test_billing_status_surfaces_pending_usage_cap_without_exposing_provider_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings(paddle_api_key=""))

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            return [{"id": str(ORGANIZATION_ID), "name": "Sturdy", "plan": "trial", "trial_ends_at": "2026-12-20T00:00:00Z", "billing_provider": None}]
        if path == "rest/v1/subscriptions":
            return []
        if path == "rest/v1/organization_usage":
            return [{"period_start": "2026-12-01", "executions_started": 3}]
        raise AssertionError(f"Unexpected request: {path}")

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    status = asyncio.run(billing.get_billing_status(admin_context(), WORKSPACE_ID))

    assert status["plan"] == "trial"
    assert status["usage"]["executions_started"] == 3
    assert status["usage"]["execution_limit"] is None
    assert status["usage_limit_pending"] is True
    assert status["sandbox_checkout_available"] is False
    assert status["live_checkout_enabled"] is False
    assert "billing_customer_id" not in str(status)


def test_webhook_is_verified_then_processed_by_atomic_idempotency_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {
        "event_id": "evt_subscription_test_1",
        "event_type": "subscription.activated",
        "data": {
            "id": "sub_test_123",
            "customer_id": "ctm_test_123",
            "status": "active",
            "custom_data": {"sturdy_organization_id": str(ORGANIZATION_ID), "sturdy_plan": "standard"},
            "items": [{"price": {"id": STANDARD_PRICE_ID}}],
            "current_billing_period": {"ends_at": "2027-01-01T00:00:00Z"},
        },
    }
    raw_body = json.dumps(event, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_SECRET.encode(), timestamp.encode() + b":" + raw_body, hashlib.sha256).hexdigest()
    calls: list[tuple[str, dict[str, object]]] = []

    async def fake_admin_request(path: str, **kwargs: object) -> bool:
        calls.append((path, kwargs))
        return True

    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    result = asyncio.run(billing.handle_paddle_webhook(raw_body, f"ts={timestamp};h1={digest}"))

    assert result == {"received": True, "processed": True, "entitlement_updated": True}
    assert len(calls) == 1
    assert calls[0][0] == "rest/v1/rpc/process_paddle_webhook_event"
    assert calls[0][1]["payload"] == {
        "p_event_id": "evt_subscription_test_1",
        "p_event_type": "subscription.activated",
        "p_organization_id": str(ORGANIZATION_ID),
        "p_plan": "standard",
        "p_subscription_id": "sub_test_123",
        "p_customer_id": "ctm_test_123",
        "p_price_id": STANDARD_PRICE_ID,
        "p_status": "active",
        "p_current_period_end": "2027-01-01T00:00:00Z",
        "p_error_code": None,
    }


def test_duplicate_paddle_event_returns_idempotent_response(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {"event_id": "evt_duplicate", "event_type": "transaction.completed", "data": {}}
    raw_body = json.dumps(event, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_SECRET.encode(), timestamp.encode() + b":" + raw_body, hashlib.sha256).hexdigest()

    async def fake_admin_request(path: str, **kwargs: object) -> bool:
        return False

    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    result = asyncio.run(billing.handle_paddle_webhook(raw_body, f"ts={timestamp};h1={digest}"))

    assert result == {"received": True, "duplicate": True}


def test_invalid_webhook_signature_never_reaches_billing_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())

    async def fail_if_called(path: str, **kwargs: object) -> Any:
        raise AssertionError("Invalid webhooks must not write billing data.")

    monkeypatch.setattr(billing, "admin_supabase_request", fail_if_called)
    with pytest.raises(HTTPException) as error:
        asyncio.run(billing.handle_paddle_webhook(b"{}", "ts=1;h1=invalid"))

    assert error.value.status_code == 401