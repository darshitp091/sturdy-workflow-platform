import asyncio
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.auth import AuthContext
from app.config import get_settings
from app.service_store import admin_supabase_request
from app.supabase_client import supabase_request

PADDLE_SANDBOX_URL = "https://sandbox-api.paddle.com"
PADDLE_SIGNATURE_TOLERANCE_SECONDS = 300
PADDLE_PRICE_ID_PATTERN = re.compile(r"^pri_[a-z0-9]{26}$")
PADDLE_SUBSCRIPTION_EVENTS = {
    "subscription.created",
    "subscription.activated",
    "subscription.updated",
    "subscription.canceled",
    "subscription.paused",
    "subscription.resumed",
    "subscription.trialing",
    "subscription.past_due",
}
PADDLE_STATUSES = {"active", "trialing", "past_due", "paused", "canceled"}


def _price_ids() -> dict[str, str]:
    settings = get_settings()
    return {"standard": settings.paddle_standard_price_id, "pro": settings.paddle_pro_price_id}


def _paddle_sandbox_ready() -> bool:
    settings = get_settings()
    price_ids = _price_ids()
    return bool(
        settings.paddle_environment == "sandbox"
        and settings.paddle_api_url.rstrip("/") == PADDLE_SANDBOX_URL
        and settings.paddle_api_key.startswith("pdl_sdbx_")
        and settings.paddle_webhook_secret
        and all(PADDLE_PRICE_ID_PATTERN.fullmatch(price_ids[plan]) for plan in ("standard", "pro"))
    )


def _checkout_disabled_reason() -> str:
    settings = get_settings()
    if settings.paddle_environment != "sandbox" or settings.paddle_api_url.rstrip("/") != PADDLE_SANDBOX_URL:
        return "Only Paddle sandbox checkout is permitted in this build."
    if not settings.paddle_api_key.startswith("pdl_sdbx_"):
        return "A Paddle sandbox API key is not configured."
    if not settings.paddle_webhook_secret:
        return "The Paddle sandbox webhook secret is not configured."
    if not all(PADDLE_PRICE_ID_PATTERN.fullmatch(value) for value in _price_ids().values()):
        return "Sandbox price IDs must be configured for Standard and Pro."
    return "Sandbox checkout is not ready."


async def _workspace_billing_context(context: AuthContext, workspace_id: UUID) -> tuple[dict[str, Any], dict[str, Any], str]:
    workspaces = await supabase_request(
        "rest/v1/workspaces",
        context.access_token,
        params={"select": "id,organization_id", "id": f"eq.{workspace_id}", "limit": "1"},
    )
    if not workspaces:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    workspace = workspaces[0]
    memberships = await supabase_request(
        "rest/v1/organization_members",
        context.access_token,
        params={
            "select": "role",
            "organization_id": f"eq.{workspace['organization_id']}",
            "user_id": f"eq.{context.user['id']}",
            "limit": "1",
        },
    )
    if not memberships:
        raise HTTPException(status_code=404, detail="Workspace not found.")
    role = str(memberships[0].get("role", ""))
    if role not in {"owner", "admin"}:
        raise HTTPException(status_code=403, detail="Only organization owners and admins can manage billing.")
    organizations = await supabase_request(
        "rest/v1/organizations",
        context.access_token,
        params={
            "select": "id,name,plan,trial_ends_at,billing_provider",
            "id": f"eq.{workspace['organization_id']}",
            "limit": "1",
        },
    )
    if not organizations:
        raise HTTPException(status_code=404, detail="Organization not found.")
    return workspace, organizations[0], role


async def get_billing_status(context: AuthContext, workspace_id: UUID) -> dict[str, Any]:
    _, organization, _ = await _workspace_billing_context(context, workspace_id)
    organization_id = str(organization["id"])
    subscriptions, usage = await asyncio.gather(
        supabase_request(
            "rest/v1/subscriptions",
            context.access_token,
            params={
                "select": "billing_provider,plan,status,current_period_end,execution_limit",
                "organization_id": f"eq.{organization_id}",
                "limit": "1",
            },
        ),
        supabase_request(
            "rest/v1/organization_usage",
            context.access_token,
            params={
                "select": "period_start,executions_started",
                "organization_id": f"eq.{organization_id}",
                "period_start": f"eq.{datetime.now(timezone.utc).date().replace(day=1).isoformat()}",
                "limit": "1",
            },
        ),
    )
    subscription = subscriptions[0] if subscriptions else None
    execution_limit = subscription.get("execution_limit") if subscription else None
    checkout_ready = _paddle_sandbox_ready()
    return {
        "organization_id": organization_id,
        "plan": organization["plan"],
        "trial_ends_at": organization["trial_ends_at"],
        "subscription": subscription,
        "usage": {
            "period_start": datetime.now(timezone.utc).date().replace(day=1).isoformat(),
            "executions_started": usage[0]["executions_started"] if usage else 0,
            "execution_limit": execution_limit,
        },
        "usage_limit_pending": execution_limit is None,
        "sandbox_checkout_available": checkout_ready,
        "live_checkout_enabled": False,
        "checkout_disabled_reason": None if checkout_ready else _checkout_disabled_reason(),
    }


async def _paddle_api_request(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    if not _paddle_sandbox_ready():
        raise HTTPException(status_code=503, detail=_checkout_disabled_reason())
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False, trust_env=False) as client:
            response = await client.post(
                f"{PADDLE_SANDBOX_URL}{path}",
                headers={"Authorization": f"Bearer {settings.paddle_api_key}", "Content-Type": "application/json"},
                json=payload,
            )
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="Paddle sandbox did not respond in time.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="Paddle sandbox is unavailable.") from error
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=503, detail="Paddle sandbox credentials are invalid or lack transaction permissions.")
    if response.status_code == 429:
        raise HTTPException(status_code=503, detail="Paddle sandbox is rate-limiting requests. Try again shortly.")
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"Paddle sandbox could not create the checkout (HTTP {response.status_code}).")
    try:
        result = response.json()
    except ValueError as error:
        raise HTTPException(status_code=502, detail="Paddle sandbox returned an invalid response.") from error
    if not isinstance(result, dict) or not isinstance(result.get("data"), dict):
        raise HTTPException(status_code=502, detail="Paddle sandbox returned an invalid transaction.")
    return result["data"]


async def create_sandbox_checkout(
    context: AuthContext,
    *,
    workspace_id: UUID,
    plan: str,
) -> dict[str, str]:
    _, organization, _ = await _workspace_billing_context(context, workspace_id)
    price_id = _price_ids().get(plan)
    if not _paddle_sandbox_ready() or not price_id:
        raise HTTPException(status_code=503, detail=_checkout_disabled_reason())

    transaction = await _paddle_api_request("/transactions", {
        "items": [{"price_id": price_id, "quantity": 1}],
        "collection_mode": "automatic",
        "custom_data": {
            "sturdy_organization_id": str(organization["id"]),
            "sturdy_plan": plan,
        },
    })
    transaction_id = transaction.get("id")
    if not isinstance(transaction_id, str) or not transaction_id.startswith("txn_"):
        raise HTTPException(status_code=502, detail="Paddle sandbox did not return a transaction ID.")
    return {"transaction_id": transaction_id}


def verify_paddle_signature(raw_body: bytes, signature_header: str, secret: str, *, now: int | None = None) -> None:
    if not secret or not signature_header:
        raise HTTPException(status_code=401, detail="Paddle webhook signature is missing.")
    timestamp: str | None = None
    signatures: list[str] = []
    for component in signature_header.split(";"):
        key, separator, value = component.strip().partition("=")
        if not separator:
            continue
        if key == "ts":
            if timestamp is not None:
                raise HTTPException(status_code=401, detail="Paddle webhook signature is invalid.")
            timestamp = value
        elif key == "h1":
            signatures.append(value)
    if not timestamp or not signatures or not timestamp.isdecimal():
        raise HTTPException(status_code=401, detail="Paddle webhook signature is invalid.")
    timestamp_value = int(timestamp)
    current_time = int(datetime.now(timezone.utc).timestamp()) if now is None else now
    if abs(current_time - timestamp_value) > PADDLE_SIGNATURE_TOLERANCE_SECONDS:
        raise HTTPException(status_code=401, detail="Paddle webhook signature has expired.")
    signed_payload = timestamp.encode("ascii") + b":" + raw_body
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, supplied) for supplied in signatures):
        raise HTTPException(status_code=401, detail="Paddle webhook signature is invalid.")


def _webhook_subscription_data(event: dict[str, Any]) -> dict[str, Any] | None:
    event_type = event.get("event_type")
    data = event.get("data")
    if event_type not in PADDLE_SUBSCRIPTION_EVENTS or not isinstance(data, dict):
        return None
    return data


def _webhook_plan_and_price(data: dict[str, Any]) -> tuple[str, str, str, str] | None:
    custom_data = data.get("custom_data")
    if not isinstance(custom_data, dict):
        return None
    organization_id = custom_data.get("sturdy_organization_id")
    plan = custom_data.get("sturdy_plan")
    try:
        organization_id = str(UUID(organization_id))
    except (ValueError, TypeError, AttributeError):
        return None
    if plan not in {"standard", "pro"}:
        return None
    subscription_id = data.get("id")
    if not isinstance(subscription_id, str) or not subscription_id.startswith("sub_"):
        return None
    item_prices = []
    items = data.get("items")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            price = item.get("price")
            price_id = price.get("id") if isinstance(price, dict) else item.get("price_id")
            if isinstance(price_id, str):
                item_prices.append(price_id)
    expected_price_id = _price_ids()[plan]
    if not expected_price_id or expected_price_id not in item_prices:
        return None
    return organization_id, plan, subscription_id, expected_price_id


async def handle_paddle_webhook(raw_body: bytes, signature_header: str) -> dict[str, Any]:
    settings = get_settings()
    if settings.paddle_environment != "sandbox" or settings.paddle_api_url.rstrip("/") != PADDLE_SANDBOX_URL:
        raise HTTPException(status_code=503, detail="Only sandbox Paddle webhooks are enabled.")
    verify_paddle_signature(raw_body, signature_header, settings.paddle_webhook_secret)
    try:
        event = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise HTTPException(status_code=400, detail="Paddle webhook body is invalid JSON.") from error
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Paddle webhook body is invalid.")
    event_id = event.get("event_id")
    event_type = event.get("event_type")
    if not isinstance(event_id, str) or not event_id.startswith("evt_") or not isinstance(event_type, str):
        raise HTTPException(status_code=400, detail="Paddle webhook event identifiers are invalid.")

    subscription_data = _webhook_subscription_data(event)
    organization_id: str | None = None
    plan: str | None = None
    subscription_id: str | None = None
    price_id: str | None = None
    customer_id: str | None = None
    status_value: str | None = None
    current_period_end: str | None = None
    processing_error_code: str | None = None

    if subscription_data is None:
        processing_error_code = "ignored_event_type"
    else:
        plan_details = _webhook_plan_and_price(subscription_data)
        if plan_details is None:
            processing_error_code = "unmatched_sandbox_subscription"
        else:
            organization_id, plan, subscription_id, price_id = plan_details
            raw_status = subscription_data.get("status")
            raw_customer_id = subscription_data.get("customer_id")
            period = subscription_data.get("current_billing_period")
            raw_period_end = period.get("ends_at") if isinstance(period, dict) else None
            if raw_status not in PADDLE_STATUSES or not isinstance(raw_customer_id, str) or not raw_customer_id.startswith("ctm_"):
                processing_error_code = "invalid_subscription_fields"
            else:
                status_value = raw_status
                customer_id = raw_customer_id
                current_period_end = raw_period_end if isinstance(raw_period_end, str) else None

    processed = await admin_supabase_request(
        "rest/v1/rpc/process_paddle_webhook_event",
        method="POST",
        payload={
            "p_event_id": event_id,
            "p_event_type": event_type,
            "p_organization_id": organization_id,
            "p_plan": plan,
            "p_subscription_id": subscription_id,
            "p_customer_id": customer_id,
            "p_price_id": price_id,
            "p_status": status_value,
            "p_current_period_end": current_period_end,
            "p_error_code": processing_error_code,
        },
    )
    if isinstance(processed, list) and processed:
        processed = processed[0]
    if not processed:
        return {"received": True, "duplicate": True}
    return {
        "received": True,
        "processed": True,
        "entitlement_updated": processing_error_code is None and organization_id is not None,
    }