import asyncio
import hashlib
import hmac
import json
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException

import app.billing as billing
import app.config as app_config
from app.auth import AuthContext

USER_ID = UUID("d01d9d35-4c44-4c89-9d6f-587a90335b0a")
WORKSPACE_ID = UUID("6f36b05c-13e1-4ad9-98a6-c56da00da233")
ORGANIZATION_ID = UUID("2a3ce957-9e90-4438-a933-a52f6597e747")
WEBHOOK_SECRET = "pdl_ntfset_test-webhook-secret"
STANDARD_PRICE_ID = "pri_" + "a" * 26
PRO_PRICE_ID = "pri_" + "b" * 26
STANDARD_TRIAL_PRICE_ID = "pri_" + "c" * 26
PRO_TRIAL_PRICE_ID = "pri_" + "d" * 26
STANDARD_ANNUAL_PRICE_ID = "pri_" + "e" * 26
PRO_ANNUAL_PRICE_ID = "pri_" + "f" * 26
STANDARD_ANNUAL_TRIAL_PRICE_ID = "pri_" + "g" * 26
PRO_ANNUAL_TRIAL_PRICE_ID = "pri_" + "h" * 26


def admin_context() -> AuthContext:
    return AuthContext(access_token="user-access-token", user={"id": str(USER_ID)})


def sandbox_settings(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "paddle_environment": "sandbox",
        "paddle_api_url": billing.PADDLE_SANDBOX_URL,
        "paddle_api_key": "pdl_sdbx_apikey_test-value",
        "paddle_webhook_secret": WEBHOOK_SECRET,
        "paddle_live_checkout_enabled": False,
        "paddle_standard_price_id": STANDARD_PRICE_ID,
        "paddle_pro_price_id": PRO_PRICE_ID,
        "paddle_standard_trial_price_id": STANDARD_TRIAL_PRICE_ID,
        "paddle_pro_trial_price_id": PRO_TRIAL_PRICE_ID,
        "paddle_standard_annual_price_id": "",
        "paddle_pro_annual_price_id": "",
        "paddle_standard_annual_trial_price_id": "",
        "paddle_pro_annual_trial_price_id": "",
        "paddle_standard_execution_limit": None,
        "paddle_pro_execution_limit": None,
        "supabase_url": "https://supabase.test",
        "supabase_service_role_key": "service-role-test",
    }
    values.update(overrides)
    return SimpleNamespace(**values)


def annual_settings(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "paddle_standard_annual_price_id": STANDARD_ANNUAL_PRICE_ID,
        "paddle_pro_annual_price_id": PRO_ANNUAL_PRICE_ID,
        "paddle_standard_annual_trial_price_id": STANDARD_ANNUAL_TRIAL_PRICE_ID,
        "paddle_pro_annual_trial_price_id": PRO_ANNUAL_TRIAL_PRICE_ID,
    }
    values.update(overrides)
    return sandbox_settings(**values)


def test_annual_prices_are_optional_for_monthly_checkout_and_require_four_distinct_ids() -> None:
    monthly_only = sandbox_settings()
    configured = annual_settings()

    assert billing._paddle_mode_ready(monthly_only) is True
    assert billing._annual_billing_available(monthly_only) is False
    assert billing._annual_billing_available(configured) is True
    assert billing._plan_for_price_id(STANDARD_ANNUAL_TRIAL_PRICE_ID, configured) == ("standard", True)
    assert billing._plan_for_price_id(PRO_ANNUAL_PRICE_ID, configured) == ("pro", False)
    assert billing._billing_interval_for_price_id(STANDARD_ANNUAL_PRICE_ID, configured) == "yearly"
    assert billing._billing_interval_for_price_id(STANDARD_PRICE_ID, configured) == "monthly"
    colliding_prices = annual_settings(paddle_pro_annual_price_id=STANDARD_ANNUAL_PRICE_ID)
    assert billing._annual_billing_available(colliding_prices) is False
    assert billing._plan_for_price_id(STANDARD_ANNUAL_PRICE_ID, colliding_prices) is None
    assert billing._annual_billing_available(annual_settings(paddle_standard_price_id="invalid")) is False


def test_settings_read_optional_annual_price_ids(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PADDLE_STANDARD_ANNUAL_PRICE_ID", STANDARD_ANNUAL_PRICE_ID)
    monkeypatch.setenv("PADDLE_PRO_ANNUAL_PRICE_ID", PRO_ANNUAL_PRICE_ID)
    monkeypatch.setenv("PADDLE_STANDARD_ANNUAL_TRIAL_PRICE_ID", STANDARD_ANNUAL_TRIAL_PRICE_ID)
    monkeypatch.setenv("PADDLE_PRO_ANNUAL_TRIAL_PRICE_ID", PRO_ANNUAL_TRIAL_PRICE_ID)

    settings = app_config.get_settings()

    assert settings.paddle_standard_annual_price_id == STANDARD_ANNUAL_PRICE_ID
    assert settings.paddle_pro_annual_price_id == PRO_ANNUAL_PRICE_ID
    assert settings.paddle_standard_annual_trial_price_id == STANDARD_ANNUAL_TRIAL_PRICE_ID
    assert settings.paddle_pro_annual_trial_price_id == PRO_ANNUAL_TRIAL_PRICE_ID


def live_settings(**overrides: object) -> SimpleNamespace:
    values: dict[str, object] = {
        "paddle_environment": "live",
        "paddle_api_url": "https://api.paddle.com",
        "paddle_api_key": "pdl_live_apikey_test-value",
        "paddle_live_checkout_enabled": True,
        "paddle_standard_execution_limit": 100,
        "paddle_pro_execution_limit": 500,
    }
    values.update(overrides)
    return sandbox_settings(**values)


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
        if path == "rest/v1/subscriptions":
            return []
        return [{"id": str(ORGANIZATION_ID), "name": "Sturdy", "plan": "trial", "trial_started_at": "2026-12-10T00:00:00Z", "trial_ends_at": "2026-12-20T00:00:00Z", "billing_provider": None, "billing_customer_id": None}]

    paddle_calls: list[tuple[str, dict[str, object]]] = []

    async def fake_paddle_request(path: str, payload: dict[str, object]) -> dict[str, object]:
        paddle_calls.append((path, payload))
        return {"id": "txn_sandbox_test"}

    checkout_rpc_calls: list[str] = []

    async def fake_admin_request(path: str, **kwargs: object) -> bool:
        checkout_rpc_calls.append(path)
        return True

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fake_paddle_request)
    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    result = asyncio.run(billing.create_paddle_checkout(
        admin_context(), workspace_id=WORKSPACE_ID, plan="pro"
    ))

    assert result == {"transaction_id": "txn_sandbox_test"}
    assert paddle_calls[0][0] == "/transactions"
    assert paddle_calls[0][1] == {
        "items": [{"price_id": PRO_PRICE_ID, "quantity": 1}],
        "collection_mode": "automatic",
        "custom_data": {
            "sturdy_organization_id": str(ORGANIZATION_ID),
            "sturdy_plan": "pro",
            "sturdy_billing_interval": "monthly",
        },
    }
    assert supabase_calls == [
        "rest/v1/workspaces",
        "rest/v1/organization_members",
        "rest/v1/organizations",
        "rest/v1/subscriptions",
    ]
    assert checkout_rpc_calls == [
        "rest/v1/rpc/reserve_paddle_checkout",
        "rest/v1/rpc/finalize_paddle_checkout",
    ]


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
        asyncio.run(billing.create_paddle_checkout(admin_context(), workspace_id=WORKSPACE_ID, plan="standard"))
    assert unauthorized.value.status_code == 403

    async def owner_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "admin"}]
        return [{"id": str(ORGANIZATION_ID), "name": "Sturdy", "plan": "trial", "trial_started_at": "2026-12-10T00:00:00Z", "trial_ends_at": "2026-12-20T00:00:00Z", "billing_provider": None}]

    monkeypatch.setattr(billing, "supabase_request", owner_request)
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings(
        paddle_environment="live",
        paddle_api_url="https://api.paddle.com",
        paddle_api_key="pdl_live_apikey_live-value",
    ))
    with pytest.raises(HTTPException) as live_blocked:
        asyncio.run(billing.create_paddle_checkout(admin_context(), workspace_id=WORKSPACE_ID, plan="standard"))
    assert live_blocked.value.status_code == 503
    assert "Live checkout is disabled" in live_blocked.value.detail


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

    async def fake_admin_request(path: str, **kwargs: object) -> list[dict[str, object]]:
        if path in {"rest/v1/subscriptions", "rest/v1/billing_transactions"}:
            return []
        raise AssertionError(f"Unexpected admin request: {path}")

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    status = asyncio.run(billing.get_billing_status(admin_context(), WORKSPACE_ID))

    assert status["plan"] == "trial"
    assert status["usage"]["executions_started"] == 3
    assert status["usage"]["execution_limit"] is None
    assert status["usage_limit_pending"] is True
    assert status["sandbox_checkout_available"] is False
    assert status["live_checkout_enabled"] is False
    assert status["can_manage"] is True
    assert status["annual_billing_available"] is False
    assert "billing_customer_id" not in str(status)


def test_workspace_member_can_read_sanitized_billing_status_without_management_rights(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: annual_settings(paddle_api_key=""))

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "member"}]
        if path == "rest/v1/organizations":
            return [{"id": str(ORGANIZATION_ID), "name": "Sturdy", "plan": "standard", "trial_started_at": "2026-12-10T00:00:00Z", "trial_ends_at": "2026-12-17T00:00:00Z", "billing_provider": "paddle"}]
        if path == "rest/v1/organization_usage":
            return []
        raise AssertionError(f"Unexpected user-scoped request: {path}")

    async def fake_admin_request(path: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/subscriptions":
            return [{"billing_provider": "paddle", "billing_subscription_id": "sub_private", "plan": "standard", "status": "active", "current_period_end": "2027-01-01T00:00:00Z", "scheduled_cancel_at": None, "execution_limit": 100, "price_id": STANDARD_ANNUAL_PRICE_ID}]
        if path == "rest/v1/billing_transactions":
            return []
        raise AssertionError(f"Unexpected admin request: {path}")

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    status = asyncio.run(billing.get_billing_status(admin_context(), WORKSPACE_ID))

    assert status["can_manage"] is False
    assert status["subscription"]["status"] == "active"
    assert status["subscription"]["billing_interval"] == "yearly"
    assert status["annual_billing_available"] is True
    assert "billing_subscription_id" not in str(status)


def test_webhook_is_verified_then_processed_by_atomic_idempotency_rpc(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {
        "event_id": "evt_subscription_test_1",
        "event_type": "subscription.activated",
        "occurred_at": "2026-12-23T12:00:00Z",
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
        "p_occurred_at": "2026-12-23T12:00:00+00:00",
        "p_organization_id": str(ORGANIZATION_ID),
        "p_plan": "standard",
        "p_subscription_id": "sub_test_123",
        "p_customer_id": "ctm_test_123",
        "p_price_id": STANDARD_PRICE_ID,
        "p_status": "active",
        "p_current_period_end": "2027-01-01T00:00:00Z",
        "p_trial_ends_at": None,
        "p_scheduled_cancel_at": None,
        "p_trial_started_at": None,
        "p_trial_price": False,
        "p_execution_limit": None,
        "p_error_code": None,
    }


def test_trial_price_marks_trial_used_even_when_first_received_event_is_active(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {
        "event_id": "evt_trial_price_active",
        "event_type": "subscription.activated",
        "occurred_at": "2026-12-24T12:00:00Z",
        "data": {
            "id": "sub_trial_active",
            "customer_id": "ctm_trial_active",
            "status": "active",
            "started_at": "2026-12-17T12:00:00Z",
            "next_billed_at": "2027-01-17T12:00:00Z",
            "custom_data": {"sturdy_organization_id": str(ORGANIZATION_ID)},
            "items": [{"price": {"id": STANDARD_TRIAL_PRICE_ID}}],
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

    assert result["entitlement_updated"] is True
    assert calls[0][1]["payload"]["p_trial_price"] is True
    assert calls[0][1]["payload"]["p_trial_started_at"] == "2026-12-17T12:00:00Z"


def test_trialing_webhook_rejects_a_no_trial_price(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {
        "event_id": "evt_wrong_trial_price",
        "event_type": "subscription.trialing",
        "occurred_at": "2026-12-24T12:00:00Z",
        "data": {
            "id": "sub_wrong_trial_price",
            "customer_id": "ctm_wrong_trial_price",
            "status": "trialing",
            "next_billed_at": "2026-12-31T12:00:00Z",
            "custom_data": {"sturdy_organization_id": str(ORGANIZATION_ID)},
            "items": [{"price": {"id": STANDARD_PRICE_ID}}],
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

    assert result["entitlement_updated"] is False
    assert calls[0][1]["payload"]["p_error_code"] == "invalid_trial_price_or_end"


def test_duplicate_paddle_event_returns_idempotent_response(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {"event_id": "evt_duplicate", "event_type": "transaction.completed", "occurred_at": "2026-12-23T12:00:00Z", "data": {}}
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


@pytest.mark.parametrize(
    ("overrides", "expected"),
    [
        ({}, True),
        ({"paddle_live_checkout_enabled": False}, False),
        ({"paddle_standard_execution_limit": None}, False),
        ({"paddle_pro_execution_limit": 50}, False),
        ({"paddle_api_url": "https://untrusted.example"}, False),
        ({"paddle_api_url": "https://api.paddle.com/v1"}, False),
        ({"paddle_api_url": "https://api.paddle.com:443"}, False),
        ({"paddle_api_url": "https://user@api.paddle.com"}, False),
        ({"paddle_api_url": "https://api.paddle.com?redirect=elsewhere"}, False),
        ({"paddle_api_url": "https://api.paddle.com#fragment"}, False),
        ({"paddle_api_key": "pdl_sdbx_apikey_wrong-environment"}, False),
    ],
)
def test_live_checkout_status_requires_explicit_safe_configuration(
    monkeypatch: pytest.MonkeyPatch,
    overrides: dict[str, object],
    expected: bool,
) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: live_settings(**overrides))

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            return [{"id": str(ORGANIZATION_ID), "name": "Sturdy", "plan": "trial", "trial_ends_at": "2026-12-20T00:00:00Z", "billing_provider": None}]
        if path == "rest/v1/organization_usage":
            return []
        raise AssertionError(f"Unexpected request: {path}")

    async def fake_admin_request(path: str, **kwargs: object) -> list[dict[str, object]]:
        if path in {"rest/v1/subscriptions", "rest/v1/billing_transactions"}:
            return []
        raise AssertionError(f"Unexpected admin request: {path}")

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    status = asyncio.run(billing.get_billing_status(admin_context(), WORKSPACE_ID))

    assert status["live_checkout_enabled"] is expected
    assert status["sandbox_checkout_available"] is False
    assert status["checkout_environment"] == "live"


def test_paddle_live_settings_parse_opt_in_and_plan_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PADDLE_LIVE_CHECKOUT_ENABLED", "true")
    monkeypatch.setenv("PADDLE_STANDARD_EXECUTION_LIMIT", "1200")
    monkeypatch.setenv("PADDLE_PRO_EXECUTION_LIMIT", "6000")

    settings = app_config.get_settings()

    assert settings.paddle_live_checkout_enabled is True
    assert settings.paddle_standard_execution_limit == 1200
    assert settings.paddle_pro_execution_limit == 6000


@pytest.mark.parametrize("value", ["", "0", "-1", "1.5", "2147483648", "not-a-number"])
def test_paddle_execution_limit_parser_rejects_non_positive_or_out_of_range_values(
    monkeypatch: pytest.MonkeyPatch,
    value: str,
) -> None:
    monkeypatch.setenv("PADDLE_STANDARD_EXECUTION_LIMIT", value)

    assert app_config.get_settings().paddle_standard_execution_limit is None


def test_live_webhook_passes_event_time_and_approved_execution_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: live_settings())
    event = {
        "event_id": "evt_subscription_live_1",
        "event_type": "subscription.activated",
        "occurred_at": "2026-12-23T12:00:00Z",
        "data": {
            "id": "sub_live_123",
            "customer_id": "ctm_live_123",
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
    assert calls[0][0] == "rest/v1/rpc/process_paddle_webhook_event"
    assert calls[0][1]["payload"]["p_occurred_at"] == "2026-12-23T12:00:00+00:00"
    assert calls[0][1]["payload"]["p_execution_limit"] == 100


def test_live_paddle_api_request_uses_only_the_canonical_live_host(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = live_settings()
    monkeypatch.setattr(billing, "get_settings", lambda: settings)
    requests: list[tuple[str, dict[str, str], dict[str, object]]] = []

    class FakeResponse:
        status_code = 201

        @staticmethod
        def json() -> dict[str, object]:
            return {"data": {"id": "txn_live_test"}}

    class FakeClient:
        async def __aenter__(self) -> "FakeClient":
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        async def request(self, method: str, url: str, *, headers: dict[str, str], json: dict[str, object] | None) -> FakeResponse:
            requests.append((url, headers, json))
            return FakeResponse()

    monkeypatch.setattr(billing.httpx, "AsyncClient", lambda **kwargs: FakeClient())
    result = asyncio.run(billing._paddle_api_request("/transactions", {"items": []}))

    assert result == {"id": "txn_live_test"}
    assert requests[0][0] == "https://api.paddle.com/transactions"
    assert requests[0][1]["Authorization"] == f"Bearer {settings.paddle_api_key}"


def test_missing_paddle_event_time_is_rejected_before_storage(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {"event_id": "evt_missing_occurred_at", "event_type": "subscription.created", "data": {}}
    raw_body = json.dumps(event, separators=(",", ":")).encode()
    timestamp = str(int(time.time()))
    digest = hmac.new(WEBHOOK_SECRET.encode(), timestamp.encode() + b":" + raw_body, hashlib.sha256).hexdigest()

    async def fail_if_called(path: str, **kwargs: object) -> Any:
        raise AssertionError("Malformed Paddle events must not reach billing storage.")

    monkeypatch.setattr(billing, "admin_supabase_request", fail_if_called)
    with pytest.raises(HTTPException) as error:
        asyncio.run(billing.handle_paddle_webhook(raw_body, f"ts={timestamp};h1={digest}"))

    assert error.value.status_code == 400


@pytest.mark.parametrize("billing_state", ["another_provider", "active_subscription"])
def test_checkout_blocks_provider_conflicts_and_existing_subscriptions(
    monkeypatch: pytest.MonkeyPatch,
    billing_state: str,
) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            provider = "stripe" if billing_state == "another_provider" else None
            return [{"id": str(ORGANIZATION_ID), "billing_provider": provider}]
        if path == "rest/v1/subscriptions":
            return [{"billing_provider": "paddle", "status": "active"}] if billing_state == "active_subscription" else []
        raise AssertionError(f"Unexpected request: {path}")

    async def fail_if_called(path: str, payload: dict[str, object]) -> dict[str, object]:
        raise AssertionError("Conflicting billing state must be rejected before creating a transaction.")

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fail_if_called)
    with pytest.raises(HTTPException) as error:
        asyncio.run(billing.create_paddle_checkout(admin_context(), workspace_id=WORKSPACE_ID, plan="standard"))

    assert error.value.status_code == 409


def test_checkout_reservation_conflict_stops_before_paddle_request(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            return [{"id": str(ORGANIZATION_ID), "billing_provider": None}]
        if path == "rest/v1/subscriptions":
            return []
        raise AssertionError(f"Unexpected request: {path}")

    async def reject_reservation(path: str, **kwargs: object) -> bool:
        assert path == "rest/v1/rpc/reserve_paddle_checkout"
        return False

    async def fail_if_called(path: str, payload: dict[str, object]) -> dict[str, object]:
        raise AssertionError("Paddle must not create another transaction without a checkout reservation.")

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "admin_supabase_request", reject_reservation)
    monkeypatch.setattr(billing, "_paddle_api_request", fail_if_called)
    with pytest.raises(HTTPException) as error:
        asyncio.run(billing.create_paddle_checkout(admin_context(), workspace_id=WORKSPACE_ID, plan="standard"))

    assert error.value.status_code == 409


def test_new_organization_checkout_uses_trial_price_and_reserves_trial_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    reservation_payloads: list[dict[str, object]] = []
    checkout_payloads: list[dict[str, object]] = []

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            return [{"id": str(ORGANIZATION_ID), "plan": "trial", "trial_started_at": None, "trial_ends_at": None, "billing_provider": None, "billing_customer_id": None}]
        if path == "rest/v1/subscriptions":
            return []
        raise AssertionError(f"Unexpected request: {path}")

    async def fake_admin_request(path: str, **kwargs: object) -> bool:
        if path == "rest/v1/rpc/reserve_paddle_checkout":
            reservation_payloads.append(kwargs["payload"])
        return True

    async def fake_paddle_request(path: str, payload: dict[str, object]) -> dict[str, object]:
        checkout_payloads.append(payload)
        return {"id": "txn_trial_checkout"}

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fake_paddle_request)
    result = asyncio.run(billing.create_paddle_checkout(admin_context(), workspace_id=WORKSPACE_ID, plan="standard"))

    assert result == {"transaction_id": "txn_trial_checkout"}
    assert reservation_payloads == [{"p_organization_id": str(ORGANIZATION_ID), "p_plan": "standard", "p_use_trial": True}]
    assert checkout_payloads[0]["items"] == [{"price_id": STANDARD_TRIAL_PRICE_ID, "quantity": 1}]


def test_paid_rejoin_uses_no_trial_price_and_existing_paddle_customer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            return [{"id": str(ORGANIZATION_ID), "plan": "trial", "trial_started_at": "2026-12-10T00:00:00Z", "trial_ends_at": "2026-12-17T00:00:00Z", "billing_provider": "paddle", "billing_customer_id": "ctm_existing"}]
        if path == "rest/v1/subscriptions":
            return [{"billing_provider": "paddle", "status": "canceled"}]
        raise AssertionError(f"Unexpected request: {path}")

    async def fake_admin_request(path: str, **kwargs: object) -> bool:
        return True

    payloads: list[dict[str, object]] = []

    async def fake_paddle_request(path: str, payload: dict[str, object]) -> dict[str, object]:
        payloads.append(payload)
        return {"id": "txn_paid_rejoin"}

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fake_paddle_request)
    asyncio.run(billing.create_paddle_checkout(admin_context(), workspace_id=WORKSPACE_ID, plan="pro"))

    assert payloads[0]["items"] == [{"price_id": PRO_PRICE_ID, "quantity": 1}]
    assert payloads[0]["customer_id"] == "ctm_existing"


def test_trial_plan_change_previews_price_then_updates_existing_subscription(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            return [{"id": str(ORGANIZATION_ID), "plan": "standard", "trial_started_at": "2026-12-23T00:00:00Z", "trial_ends_at": "2026-12-30T00:00:00Z", "billing_provider": "paddle", "billing_customer_id": "ctm_existing"}]
        if path == "rest/v1/subscriptions":
            return [{"billing_provider": "paddle", "billing_subscription_id": "sub_trial", "plan": "standard", "status": "trialing", "current_period_end": None, "scheduled_cancel_at": None}]
        raise AssertionError(f"Unexpected request: {path}")

    paddle_calls: list[tuple[str, dict[str, object], dict[str, object]]] = []

    async def fake_paddle_request(path: str, payload: dict[str, object], **kwargs: object) -> dict[str, object]:
        paddle_calls.append((path, payload, kwargs))
        if path.endswith("/preview"):
            return {"recurring_transaction_details": {"currency_code": "INR", "totals": {"grand_total": "19900"}}}
        return {"id": "sub_trial", "status": "trialing", "items": [{"price": {"id": PRO_TRIAL_PRICE_ID}}]}

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fake_paddle_request)
    preview = asyncio.run(billing.preview_paddle_trial_plan(admin_context(), workspace_id=WORKSPACE_ID, plan="pro"))
    result = asyncio.run(billing.update_paddle_trial_plan(
        admin_context(), workspace_id=WORKSPACE_ID, plan="pro", expected_amount="19900", expected_currency_code="INR"
    ))

    assert preview == {"plan": "pro", "billing_interval": "monthly", "amount": "19900", "currency_code": "INR"}
    assert result == {"plan": "pro", "billing_interval": "monthly", "status": "trialing"}
    assert [call[0] for call in paddle_calls] == [
        "/subscriptions/sub_trial/preview",
        "/subscriptions/sub_trial/preview",
        "/subscriptions/sub_trial",
    ]
    assert paddle_calls[-1][1]["items"] == [{"price_id": PRO_TRIAL_PRICE_ID, "quantity": 1}]
    assert paddle_calls[-1][1]["proration_billing_mode"] == "do_not_bill"


@pytest.mark.parametrize(
    ("trial_started_at", "expected_price_id"),
    [
        (None, STANDARD_ANNUAL_TRIAL_PRICE_ID),
        ("2026-12-23T00:00:00Z", STANDARD_ANNUAL_PRICE_ID),
    ],
)
def test_annual_checkout_uses_trial_or_rejoin_price_without_falling_back_to_monthly(
    monkeypatch: pytest.MonkeyPatch,
    trial_started_at: str | None,
    expected_price_id: str,
) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: annual_settings())

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/subscriptions":
            return []
        return [{
            "id": str(ORGANIZATION_ID),
            "name": "Sturdy",
            "plan": "trial",
            "trial_started_at": trial_started_at,
            "trial_ends_at": "2026-12-30T00:00:00Z",
            "billing_provider": None,
            "billing_customer_id": None,
        }]

    paddle_payloads: list[dict[str, object]] = []

    async def fake_paddle_request(path: str, payload: dict[str, object]) -> dict[str, object]:
        paddle_payloads.append(payload)
        return {"id": "txn_annual_test"}

    async def fake_admin_request(path: str, **kwargs: object) -> bool:
        return True

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fake_paddle_request)
    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    asyncio.run(billing.create_paddle_checkout(
        admin_context(), workspace_id=WORKSPACE_ID, plan="standard", billing_interval="yearly"
    ))

    assert paddle_payloads[0]["items"] == [{"price_id": expected_price_id, "quantity": 1}]
    assert paddle_payloads[0]["custom_data"]["sturdy_billing_interval"] == "yearly"


def test_annual_checkout_is_rejected_if_annual_prices_are_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())

    async def fake_context(*args: object, **kwargs: object) -> tuple[dict[str, object], dict[str, object], str]:
        return {}, {"id": str(ORGANIZATION_ID), "trial_started_at": None}, "owner"

    monkeypatch.setattr(billing, "_workspace_billing_context", fake_context)
    with pytest.raises(HTTPException) as unavailable:
        asyncio.run(billing.create_paddle_checkout(
            admin_context(), workspace_id=WORKSPACE_ID, plan="standard", billing_interval="yearly"
        ))

    assert unavailable.value.status_code == 503
    assert "annual recurring price IDs" in unavailable.value.detail


def test_trial_plan_can_switch_from_monthly_to_yearly_without_charging(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = annual_settings()
    monkeypatch.setattr(billing, "get_settings", lambda: settings)

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            return [{
                "id": str(ORGANIZATION_ID),
                "plan": "standard",
                "trial_started_at": "2026-12-23T00:00:00Z",
                "trial_ends_at": "2026-12-30T00:00:00Z",
                "billing_provider": "paddle",
                "billing_customer_id": "ctm_existing",
            }]
        if path == "rest/v1/subscriptions":
            return [{
                "billing_provider": "paddle",
                "billing_subscription_id": "sub_trial",
                "plan": "standard",
                "status": "trialing",
                "price_id": STANDARD_TRIAL_PRICE_ID,
            }]
        raise AssertionError(f"Unexpected request: {path}")

    paddle_calls: list[tuple[str, dict[str, object], dict[str, object]]] = []

    async def fake_paddle_request(path: str, payload: dict[str, object], **kwargs: object) -> dict[str, object]:
        paddle_calls.append((path, payload, kwargs))
        if path.endswith("/preview"):
            return {"recurring_transaction_details": {"currency_code": "USD", "totals": {"grand_total": "47040"}}}
        return {"id": "sub_trial", "status": "trialing", "items": [{"price": {"id": STANDARD_ANNUAL_TRIAL_PRICE_ID}}]}

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fake_paddle_request)
    preview = asyncio.run(billing.preview_paddle_trial_plan(
        admin_context(), workspace_id=WORKSPACE_ID, plan="standard", billing_interval="yearly"
    ))
    result = asyncio.run(billing.update_paddle_trial_plan(
        admin_context(),
        workspace_id=WORKSPACE_ID,
        plan="standard",
        billing_interval="yearly",
        expected_amount="47040",
        expected_currency_code="USD",
    ))

    assert preview == {"plan": "standard", "billing_interval": "yearly", "amount": "47040", "currency_code": "USD"}
    assert result == {"plan": "standard", "billing_interval": "yearly", "status": "trialing"}
    assert paddle_calls[-1][1]["items"] == [{"price_id": STANDARD_ANNUAL_TRIAL_PRICE_ID, "quantity": 1}]
    assert paddle_calls[-1][1]["proration_billing_mode"] == "do_not_bill"


def test_cancel_within_two_days_requests_full_refund_but_keeps_access_pending_paddle(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    paid_at = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()

    async def fake_supabase_request(path: str, access_token: str, **kwargs: object) -> list[dict[str, object]]:
        if path == "rest/v1/workspaces":
            return [{"id": str(WORKSPACE_ID), "organization_id": str(ORGANIZATION_ID)}]
        if path == "rest/v1/organization_members":
            return [{"role": "owner"}]
        if path == "rest/v1/organizations":
            return [{"id": str(ORGANIZATION_ID), "plan": "standard", "trial_started_at": "2026-12-10T00:00:00Z", "trial_ends_at": "2026-12-17T00:00:00Z", "billing_provider": "paddle", "billing_customer_id": "ctm_existing"}]
        if path == "rest/v1/subscriptions":
            return [{"billing_provider": "paddle", "billing_subscription_id": "sub_active", "plan": "standard", "status": "active", "current_period_end": "2027-01-17T00:00:00Z", "scheduled_cancel_at": None}]
        if path == "rest/v1/billing_transactions":
            return [{"paddle_transaction_id": "txn_recent", "paid_at": paid_at, "refund_status": "none"}]
        raise AssertionError(f"Unexpected request: {path}")

    admin_calls: list[tuple[str, dict[str, object]]] = []

    async def fake_admin_request(path: str, **kwargs: object) -> object:
        admin_calls.append((path, kwargs))
        if path == "rest/v1/rpc/reserve_paddle_refund":
            return {"eligible": True, "status": "requested"}
        return None

    paddle_calls: list[tuple[str, dict[str, object]]] = []

    async def fake_paddle_request(path: str, payload: dict[str, object] | None = None, **kwargs: object) -> dict[str, object]:
        paddle_calls.append((path, payload or {}))
        if path.endswith("/cancel"):
            return {"id": "sub_active", "status": "active", "scheduled_change": {"action": "cancel", "effective_at": "2027-01-17T00:00:00Z"}}
        return {"id": "adj_refund", "status": "pending_approval"}

    monkeypatch.setattr(billing, "supabase_request", fake_supabase_request)
    monkeypatch.setattr(billing, "admin_supabase_request", fake_admin_request)
    monkeypatch.setattr(billing, "_paddle_api_request", fake_paddle_request)
    result = asyncio.run(billing.cancel_paddle_subscription(admin_context(), workspace_id=WORKSPACE_ID))

    assert result == {"status": "active", "effective_at": "2027-01-17T00:00:00Z", "refund_status": "pending_approval"}
    assert paddle_calls[0] == ("/subscriptions/sub_active/cancel", {"effective_from": "next_billing_period"})
    assert paddle_calls[1][0] == "/adjustments"
    assert paddle_calls[1][1]["transaction_id"] == "txn_recent"
    assert paddle_calls[1][1]["type"] == "full"
    assert "rest/v1/rpc/reserve_paddle_refund" in [call[0] for call in admin_calls]


def test_paid_transaction_webhook_records_successful_recurring_charge(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {
        "event_id": "evt_transaction_paid",
        "event_type": "transaction.completed",
        "occurred_at": "2026-12-24T12:00:00Z",
        "data": {
            "id": "txn_paid_123",
            "subscription_id": "sub_test_123",
            "status": "completed",
            "currency_code": "INR",
            "details": {"totals": {"grand_total": "9900"}},
            "custom_data": {"sturdy_organization_id": str(ORGANIZATION_ID)},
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

    assert result["transaction_recorded"] is True
    assert calls[0][0] == "rest/v1/rpc/process_paddle_transaction_event"
    assert calls[0][1]["payload"]["p_transaction_id"] == "txn_paid_123"
    assert calls[0][1]["payload"]["p_paid"] is True
    assert calls[0][1]["payload"]["p_environment"] == "sandbox"


def test_approved_refund_adjustment_webhook_is_processed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(billing, "get_settings", lambda: sandbox_settings())
    event = {
        "event_id": "evt_adjustment_approved",
        "event_type": "adjustment.updated",
        "occurred_at": "2026-12-24T12:00:00Z",
        "data": {"id": "adj_test_123", "action": "refund", "status": "approved", "transaction_id": "txn_paid_123"},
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

    assert result["refund_status_updated"] is True
    assert calls[0][0] == "rest/v1/rpc/process_paddle_adjustment_event"
    assert calls[0][1]["payload"]["p_status"] == "approved"
    assert calls[0][1]["payload"]["p_transaction_id"] == "txn_paid_123"