import asyncio
import hashlib
import hmac
import json
import re
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any
from uuid import UUID

import httpx
from fastapi import HTTPException

from app.auth import AuthContext
from app.config import get_settings
from app.service_store import admin_supabase_request
from app.supabase_client import supabase_request

PADDLE_API_URLS = {"sandbox": "https://sandbox-api.paddle.com", "live": "https://api.paddle.com"}
PADDLE_API_KEY_PREFIXES = {"sandbox": "pdl_sdbx_apikey_", "live": "pdl_live_apikey_"}
PADDLE_SANDBOX_URL = PADDLE_API_URLS["sandbox"]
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
PADDLE_TRANSACTION_EVENTS = {"transaction.completed"}
PADDLE_ADJUSTMENT_EVENTS = {"adjustment.created", "adjustment.updated"}
PADDLE_STATUSES = {"active", "trialing", "past_due", "paused", "canceled"}


def _price_ids(settings: Any | None = None, billing_interval: str = "monthly") -> dict[str, str]:
    settings = settings or get_settings()
    if billing_interval == "yearly":
        return {"standard": settings.paddle_standard_annual_price_id, "pro": settings.paddle_pro_annual_price_id}
    return {"standard": settings.paddle_standard_price_id, "pro": settings.paddle_pro_price_id}


def _trial_price_ids(settings: Any | None = None, billing_interval: str = "monthly") -> dict[str, str]:
    settings = settings or get_settings()
    if billing_interval == "yearly":
        return {
            "standard": settings.paddle_standard_annual_trial_price_id,
            "pro": settings.paddle_pro_annual_trial_price_id,
        }
    return {"standard": settings.paddle_standard_trial_price_id, "pro": settings.paddle_pro_trial_price_id}


def _all_price_ids(settings: Any | None = None) -> dict[str, str]:
    return {**_price_ids(settings), **{f"{plan}_trial": price_id for plan, price_id in _trial_price_ids(settings).items()}}


def _annual_billing_available(settings: Any | None = None) -> bool:
    settings = settings or get_settings()
    annual_ids = [*_price_ids(settings, "yearly").values(), *_trial_price_ids(settings, "yearly").values()]
    all_ids = [*_all_price_ids(settings).values(), *annual_ids]
    return (
        all(PADDLE_PRICE_ID_PATTERN.fullmatch(price_id or "") for price_id in all_ids)
        and len(set(all_ids)) == 8
    )


def _plan_for_price_id(price_id: str, settings: Any | None = None) -> tuple[str, bool] | None:
    settings = settings or get_settings()
    for billing_interval in ("monthly", "yearly"):
        if billing_interval == "yearly" and not _annual_billing_available(settings):
            continue
        for plan, configured_price_id in _trial_price_ids(settings, billing_interval).items():
            if configured_price_id and price_id == configured_price_id:
                return plan, True
        for plan, configured_price_id in _price_ids(settings, billing_interval).items():
            if configured_price_id and price_id == configured_price_id:
                return plan, False
    return None


def _billing_interval_for_price_id(price_id: str | None, settings: Any | None = None) -> str | None:
    settings = settings or get_settings()
    for billing_interval in ("monthly", "yearly"):
        if billing_interval == "yearly" and not _annual_billing_available(settings):
            continue
        configured_ids = [*_price_ids(settings, billing_interval).values(), *_trial_price_ids(settings, billing_interval).values()]
        if price_id and price_id in configured_ids:
            return billing_interval
    return None


def _paddle_mode_ready(settings: Any) -> bool:
    environment = settings.paddle_environment
    price_ids = _all_price_ids(settings)
    if environment not in PADDLE_API_URLS:
        return False
    if settings.paddle_api_url.rstrip("/") != PADDLE_API_URLS[environment]:
        return False
    if not settings.paddle_api_key.startswith(PADDLE_API_KEY_PREFIXES[environment]) or not settings.paddle_webhook_secret:
        return False
    if not all(PADDLE_PRICE_ID_PATTERN.fullmatch(price_id) for price_id in price_ids.values()):
        return False
    if len(set(price_ids.values())) != 4:
        return False
    if environment == "live" and not all(
        isinstance(limit, int) and limit > 0
        for limit in (settings.paddle_standard_execution_limit, settings.paddle_pro_execution_limit)
    ):
        return False
    if environment == "live" and settings.paddle_pro_execution_limit <= settings.paddle_standard_execution_limit:
        return False
    return True


def _paddle_sandbox_ready(settings: Any | None = None) -> bool:
    settings = settings or get_settings()
    return settings.paddle_environment == "sandbox" and _paddle_mode_ready(settings)


def _paddle_live_ready(settings: Any | None = None) -> bool:
    settings = settings or get_settings()
    return (
        settings.paddle_environment == "live"
        and settings.paddle_live_checkout_enabled
        and _paddle_mode_ready(settings)
    )


def _paddle_webhook_ready(settings: Any) -> bool:
    return _paddle_mode_ready(settings)


def _paddle_checkout_ready(settings: Any) -> bool:
    if settings.paddle_environment == "sandbox":
        return _paddle_sandbox_ready(settings)
    return _paddle_live_ready(settings)


def _execution_limits(settings: Any) -> dict[str, int | None]:
    return {
        "standard": settings.paddle_standard_execution_limit,
        "pro": settings.paddle_pro_execution_limit,
    }


def _checkout_disabled_reason(settings: Any | None = None, billing_interval: str = "monthly") -> str:
    settings = settings or get_settings()
    if billing_interval == "yearly" and not _annual_billing_available(settings):
        return "Yearly checkout requires four distinct annual recurring price IDs for trial and no-trial Standard and Pro."
    if settings.paddle_environment not in PADDLE_API_URLS:
        return "The checkout mode must be set to sandbox or live."
    if settings.paddle_api_url.rstrip("/") != PADDLE_API_URLS[settings.paddle_environment]:
        return "The billing API URL does not match the selected checkout mode."
    if not settings.paddle_api_key.startswith(PADDLE_API_KEY_PREFIXES[settings.paddle_environment]):
        return f"A {settings.paddle_environment} billing API key is not configured."
    if not settings.paddle_webhook_secret:
        return f"The {settings.paddle_environment} billing notification secret is not configured."
    prices = _all_price_ids(settings)
    if not all(PADDLE_PRICE_ID_PATTERN.fullmatch(value) for value in prices.values()) or len(set(prices.values())) != 4:
        return f"Four different {settings.paddle_environment} recurring price IDs are required for trial and no-trial Standard and Pro."
    if settings.paddle_environment == "live":
        if not settings.paddle_live_checkout_enabled:
            return "Live checkout is disabled until billing approval is complete."
        if not all(limit and limit > 0 for limit in _execution_limits(settings).values()):
            return "Live checkout requires approved positive execution limits for Standard and Pro."
        if settings.paddle_pro_execution_limit <= settings.paddle_standard_execution_limit:
            return "The approved Pro execution limit must exceed the Standard execution limit."
    return f"{settings.paddle_environment.title()} checkout is not ready."


async def _workspace_billing_context(
    context: AuthContext,
    workspace_id: UUID,
    *,
    allow_readonly_members: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], str]:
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
    allowed_roles = {"owner", "admin", "member", "viewer"} if allow_readonly_members else {"owner", "admin"}
    if role not in allowed_roles:
        raise HTTPException(status_code=403, detail="Only organization owners and admins can manage billing.")
    organizations = await supabase_request(
        "rest/v1/organizations",
        context.access_token,
        params={
            "select": "id,name,plan,trial_started_at,trial_ends_at,billing_provider,billing_customer_id",
            "id": f"eq.{workspace['organization_id']}",
            "limit": "1",
        },
    )
    if not organizations:
        raise HTTPException(status_code=404, detail="Organization not found.")
    return workspace, organizations[0], role


async def get_billing_status(context: AuthContext, workspace_id: UUID) -> dict[str, Any]:
    _, organization, role = await _workspace_billing_context(context, workspace_id, allow_readonly_members=True)
    organization_id = str(organization["id"])
    settings = get_settings()
    subscriptions = await admin_supabase_request(
        "rest/v1/subscriptions",
        params={
            "select": "billing_provider,billing_subscription_id,plan,status,current_period_end,scheduled_cancel_at,execution_limit,price_id",
            "organization_id": f"eq.{organization_id}",
            "limit": "1",
        },
    )
    subscription_record = subscriptions[0] if subscriptions else None
    usage, transactions = await asyncio.gather(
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
        admin_supabase_request(
            "rest/v1/billing_transactions",
            params={
                "select": "refund_status,paid_at",
                "organization_id": f"eq.{organization_id}",
                "paddle_subscription_id": f"eq.{subscription_record['billing_subscription_id']}" if subscription_record else "eq.none",
                "order": "paid_at.desc",
                "limit": "1",
            },
        ),
    )
    subscription = {
        key: subscription_record.get(key)
        for key in ("billing_provider", "plan", "status", "current_period_end", "scheduled_cancel_at", "execution_limit")
    } if subscription_record else None
    if subscription and subscription_record:
        subscription["billing_interval"] = _billing_interval_for_price_id(subscription_record.get("price_id"), settings)
    execution_limit = subscription.get("execution_limit") if subscription else None
    sandbox_checkout_ready = _paddle_sandbox_ready(settings)
    live_checkout_ready = _paddle_live_ready(settings)
    checkout_ready = sandbox_checkout_ready or live_checkout_ready
    return {
        "organization_id": organization_id,
        "plan": organization["plan"],
        "trial_started_at": organization.get("trial_started_at"),
        "trial_ends_at": organization["trial_ends_at"],
        "trial_used": organization.get("trial_started_at") is not None,
        "annual_billing_available": _annual_billing_available(settings),
        "can_manage": role in {"owner", "admin"},
        "subscription": subscription,
        "latest_refund_status": transactions[0].get("refund_status") if transactions else None,
        "usage": {
            "period_start": datetime.now(timezone.utc).date().replace(day=1).isoformat(),
            "executions_started": usage[0]["executions_started"] if usage else 0,
            "execution_limit": execution_limit,
        },
        "usage_limit_pending": execution_limit is None,
        "checkout_environment": settings.paddle_environment if settings.paddle_environment in PADDLE_API_URLS else "sandbox",
        "available_execution_limits": {
            "standard": settings.paddle_standard_execution_limit if settings.paddle_environment == "live" else None,
            "pro": settings.paddle_pro_execution_limit if settings.paddle_environment == "live" else None,
        },
        "sandbox_checkout_available": sandbox_checkout_ready,
        "live_checkout_enabled": live_checkout_ready,
        "checkout_available": checkout_ready,
        "checkout_disabled_reason": None if checkout_ready else _checkout_disabled_reason(settings),
    }


def _paddle_api_configured(settings: Any) -> bool:
    environment = settings.paddle_environment
    return (
        environment in PADDLE_API_URLS
        and settings.paddle_api_url.rstrip("/") == PADDLE_API_URLS[environment]
        and settings.paddle_api_key.startswith(PADDLE_API_KEY_PREFIXES[environment])
    )


async def _paddle_api_request(
    path: str,
    payload: dict[str, Any] | None = None,
    *,
    method: str = "POST",
    checkout: bool = True,
) -> dict[str, Any]:
    settings = get_settings()
    if checkout and not _paddle_checkout_ready(settings):
        raise HTTPException(status_code=503, detail=_checkout_disabled_reason(settings))
    if not _paddle_api_configured(settings):
        raise HTTPException(status_code=503, detail=f"{settings.paddle_environment.title()} billing credentials are unavailable.")
    environment = settings.paddle_environment
    try:
        async with httpx.AsyncClient(timeout=20, follow_redirects=False, trust_env=False) as client:
            response = await client.request(
                method,
                f"{PADDLE_API_URLS[environment]}{path}",
                headers={"Authorization": f"Bearer {settings.paddle_api_key}", "Content-Type": "application/json"},
                json=payload,
            )
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail=f"The {environment} billing service did not respond in time.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail=f"The {environment} billing service is unavailable.") from error
    if response.status_code in {401, 403}:
        raise HTTPException(status_code=503, detail=f"The {environment} billing credentials are invalid or lack the required permissions.")
    if response.status_code == 429:
        raise HTTPException(status_code=503, detail=f"The {environment} billing service is rate-limiting requests. Try again shortly.")
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail=f"The {environment} billing service could not complete the request (HTTP {response.status_code}).")
    try:
        result = response.json()
    except ValueError as error:
        raise HTTPException(status_code=502, detail=f"The {environment} billing service returned an invalid response.") from error
    if not isinstance(result, dict) or not isinstance(result.get("data"), dict):
        raise HTTPException(status_code=502, detail=f"The {environment} billing service returned an invalid response.")
    return result["data"]


async def create_paddle_checkout(
    context: AuthContext,
    *,
    workspace_id: UUID,
    plan: str,
    billing_interval: str = "monthly",
) -> dict[str, str]:
    _, organization, _ = await _workspace_billing_context(context, workspace_id)
    settings = get_settings()
    if plan not in {"standard", "pro"}:
        raise HTTPException(status_code=422, detail="Choose a valid plan.")
    if billing_interval not in {"monthly", "yearly"}:
        raise HTTPException(status_code=422, detail="Choose monthly or yearly billing.")
    use_trial = organization.get("trial_started_at") is None
    if not _paddle_checkout_ready(settings):
        raise HTTPException(status_code=503, detail=_checkout_disabled_reason(settings))
    if billing_interval == "yearly" and not _annual_billing_available(settings):
        raise HTTPException(status_code=503, detail=_checkout_disabled_reason(settings, billing_interval))
    price_id = (_trial_price_ids(settings, billing_interval) if use_trial else _price_ids(settings, billing_interval)).get(plan)
    if not price_id:
        raise HTTPException(status_code=503, detail=_checkout_disabled_reason(settings, billing_interval))
    if organization.get("billing_provider") not in {None, "paddle"}:
        raise HTTPException(status_code=409, detail="This organization already uses another billing provider.")

    subscriptions = await supabase_request(
        "rest/v1/subscriptions",
        context.access_token,
        params={
            "select": "billing_provider,status",
            "organization_id": f"eq.{organization['id']}",
            "limit": "1",
        },
    )
    if subscriptions and subscriptions[0].get("status") != "canceled":
        raise HTTPException(status_code=409, detail="An existing subscription must be canceled before starting another checkout.")

    organization_id = str(organization["id"])
    reserved = await admin_supabase_request(
        "rest/v1/rpc/reserve_paddle_checkout",
        method="POST",
        payload={"p_organization_id": organization_id, "p_plan": plan, "p_use_trial": use_trial},
    )
    if not reserved:
        raise HTTPException(status_code=409, detail="A checkout is already in progress, or an active subscription exists.")

    try:
        transaction_payload: dict[str, Any] = {
            "items": [{"price_id": price_id, "quantity": 1}],
            "collection_mode": "automatic",
            "custom_data": {
                "sturdy_organization_id": organization_id,
                "sturdy_plan": plan,
                "sturdy_billing_interval": billing_interval,
            },
        }
        if not use_trial and organization.get("billing_customer_id"):
            transaction_payload["customer_id"] = organization["billing_customer_id"]
        transaction = await _paddle_api_request("/transactions", transaction_payload)
        transaction_id = transaction.get("id")
        if not isinstance(transaction_id, str) or not transaction_id.startswith("txn_"):
            raise HTTPException(status_code=502, detail="Checkout did not return a transaction reference.")
        finalized = await admin_supabase_request(
            "rest/v1/rpc/finalize_paddle_checkout",
            method="POST",
            payload={
                "p_organization_id": organization_id,
                "p_plan": plan,
                "p_transaction_id": transaction_id,
            },
        )
        if not finalized:
            raise HTTPException(status_code=503, detail="The checkout could not be safely finalized. Do not retry immediately.")
        return {"transaction_id": transaction_id}
    except Exception:
        try:
            await admin_supabase_request(
                "rest/v1/rpc/release_paddle_checkout",
                method="POST",
                payload={"p_organization_id": organization_id, "p_plan": plan},
            )
        except Exception:
            pass
        raise


async def _current_paddle_subscription(context: AuthContext, organization: dict[str, Any]) -> dict[str, Any]:
    subscriptions = await supabase_request(
        "rest/v1/subscriptions",
        context.access_token,
        params={
            "select": "billing_provider,billing_subscription_id,billing_customer_id,plan,status,current_period_end,scheduled_cancel_at,price_id",
            "organization_id": f"eq.{organization['id']}",
            "limit": "1",
        },
    )
    if not subscriptions or subscriptions[0].get("billing_provider") != "paddle":
        raise HTTPException(status_code=409, detail="There is no subscription to manage.")
    subscription = subscriptions[0]
    subscription_id = subscription.get("billing_subscription_id")
    if not isinstance(subscription_id, str) or not subscription_id.startswith("sub_"):
        raise HTTPException(status_code=409, detail="The subscription reference is unavailable.")
    return subscription


def _trial_plan_change_payload(price_id: str) -> dict[str, Any]:
    return {"items": [{"price_id": price_id, "quantity": 1}], "proration_billing_mode": "do_not_bill"}


def _preview_recurring_total(preview: dict[str, Any]) -> tuple[str, str]:
    details = preview.get("recurring_transaction_details")
    if not isinstance(details, dict):
        raise HTTPException(status_code=502, detail="The next recurring price preview is unavailable.")
    totals = details.get("totals")
    amount = totals.get("grand_total") if isinstance(totals, dict) else None
    currency = details.get("currency_code")
    if not isinstance(amount, str) or not amount.isdecimal() or not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency):
        raise HTTPException(status_code=502, detail="The recurring price preview is invalid.")
    return amount, currency


async def preview_paddle_trial_plan(
    context: AuthContext,
    *,
    workspace_id: UUID,
    plan: str,
    billing_interval: str = "monthly",
) -> dict[str, str]:
    _, organization, _ = await _workspace_billing_context(context, workspace_id)
    subscription = await _current_paddle_subscription(context, organization)
    if plan not in {"standard", "pro"}:
        raise HTTPException(status_code=422, detail="Choose a valid plan.")
    if billing_interval not in {"monthly", "yearly"}:
        raise HTTPException(status_code=422, detail="Choose monthly or yearly billing.")
    if subscription.get("status") != "trialing" or organization.get("trial_started_at") is None:
        raise HTTPException(status_code=409, detail="Plan changes are available here only during an active trial.")
    settings = get_settings()
    if subscription.get("plan") == plan and _billing_interval_for_price_id(subscription.get("price_id"), settings) == billing_interval:
        raise HTTPException(status_code=409, detail="This organization is already on that trial plan and billing interval.")
    if billing_interval == "yearly" and not _annual_billing_available(settings):
        raise HTTPException(status_code=503, detail=_checkout_disabled_reason(settings, billing_interval))
    price_id = _trial_price_ids(settings, billing_interval).get(plan)
    if not price_id or not _paddle_api_configured(settings):
        raise HTTPException(status_code=503, detail="Subscription management is not configured.")
    preview = await _paddle_api_request(
        f"/subscriptions/{subscription['billing_subscription_id']}/preview",
        _trial_plan_change_payload(price_id),
        method="PATCH",
        checkout=False,
    )
    amount, currency = _preview_recurring_total(preview)
    return {"plan": plan, "billing_interval": billing_interval, "amount": amount, "currency_code": currency}


async def update_paddle_trial_plan(
    context: AuthContext,
    *,
    workspace_id: UUID,
    plan: str,
    expected_amount: str,
    expected_currency_code: str,
    billing_interval: str = "monthly",
) -> dict[str, str]:
    _, organization, _ = await _workspace_billing_context(context, workspace_id)
    subscription = await _current_paddle_subscription(context, organization)
    if plan not in {"standard", "pro"}:
        raise HTTPException(status_code=422, detail="Choose a valid plan.")
    if billing_interval not in {"monthly", "yearly"}:
        raise HTTPException(status_code=422, detail="Choose monthly or yearly billing.")
    if subscription.get("status") != "trialing" or organization.get("trial_started_at") is None:
        raise HTTPException(status_code=409, detail="Plan changes are available here only during an active trial.")
    settings = get_settings()
    if subscription.get("plan") == plan and _billing_interval_for_price_id(subscription.get("price_id"), settings) == billing_interval:
        raise HTTPException(status_code=409, detail="This organization is already on that trial plan and billing interval.")
    if billing_interval == "yearly" and not _annual_billing_available(settings):
        raise HTTPException(status_code=503, detail=_checkout_disabled_reason(settings, billing_interval))
    price_id = _trial_price_ids(settings, billing_interval).get(plan)
    if not price_id or not _paddle_api_configured(settings):
        raise HTTPException(status_code=503, detail="Subscription management is not configured.")

    subscription_id = subscription["billing_subscription_id"]
    change_payload = _trial_plan_change_payload(price_id)
    preview = await _paddle_api_request(
        f"/subscriptions/{subscription_id}/preview", change_payload, method="PATCH", checkout=False
    )
    amount, currency = _preview_recurring_total(preview)
    if amount != expected_amount or currency != expected_currency_code:
        raise HTTPException(status_code=409, detail="The recurring price changed. Review the updated price before confirming.")

    updated = await _paddle_api_request(
        f"/subscriptions/{subscription_id}", change_payload, method="PATCH", checkout=False
    )
    items = updated.get("items")
    updated_prices = [
        item.get("price", {}).get("id") if isinstance(item, dict) and isinstance(item.get("price"), dict) else item.get("price_id")
        for item in items if isinstance(item, dict)
    ] if isinstance(items, list) else []
    if updated.get("id") != subscription_id or updated.get("status") != "trialing" or price_id not in updated_prices:
        raise HTTPException(status_code=502, detail="The requested trial plan change could not be confirmed.")
    return {"plan": plan, "billing_interval": billing_interval, "status": "trialing"}


async def _request_full_refund(
    *,
    context: AuthContext,
    organization_id: str,
    subscription_id: str,
    environment: str,
) -> str | None:
    transactions = await supabase_request(
        "rest/v1/billing_transactions",
        context.access_token,
        params={
            "select": "paddle_transaction_id,paid_at,refund_status",
            "organization_id": f"eq.{organization_id}",
            "paddle_subscription_id": f"eq.{subscription_id}",
            "environment": f"eq.{environment}",
            "order": "paid_at.desc",
            "limit": "1",
        },
    )
    if not transactions:
        return None
    transaction = transactions[0]
    if transaction.get("refund_status") != "none":
        return str(transaction.get("refund_status"))

    requested_at = datetime.now(timezone.utc).isoformat()
    reservation = await admin_supabase_request(
        "rest/v1/rpc/reserve_paddle_refund",
        method="POST",
        payload={
            "p_environment": environment,
            "p_organization_id": organization_id,
            "p_subscription_id": subscription_id,
            "p_transaction_id": transaction["paddle_transaction_id"],
            "p_requested_at": requested_at,
        },
    )
    if isinstance(reservation, list) and reservation:
        reservation = reservation[0]
    if not isinstance(reservation, dict) or not reservation.get("eligible"):
        return str(reservation.get("status")) if isinstance(reservation, dict) else "submission_unknown"

    try:
        adjustment = await _paddle_api_request(
            "/adjustments",
            {
                "action": "refund",
                "type": "full",
                "transaction_id": transaction["paddle_transaction_id"],
                "reason": "Customer cancellation within Sturdy's two-day refund request window.",
            },
            checkout=False,
        )
        adjustment_id = adjustment.get("id")
        refund_status = adjustment.get("status")
        if not isinstance(adjustment_id, str) or not adjustment_id.startswith("adj_") or refund_status not in {"pending_approval", "approved", "rejected"}:
            refund_status = "submission_unknown"
        else:
            await admin_supabase_request(
                "rest/v1/billing_transactions",
                method="PATCH",
                params={
                    "environment": f"eq.{environment}",
                    "paddle_transaction_id": f"eq.{transaction['paddle_transaction_id']}",
                    "refund_status": "eq.requested",
                },
                payload={
                    "refund_adjustment_id": adjustment_id,
                    "refund_status": refund_status,
                    "refund_event_occurred_at": datetime.now(timezone.utc).isoformat(),
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                },
            )
        if refund_status == "submission_unknown":
            await admin_supabase_request(
                "rest/v1/billing_transactions",
                method="PATCH",
                params={
                    "environment": f"eq.{environment}",
                    "paddle_transaction_id": f"eq.{transaction['paddle_transaction_id']}",
                    "refund_status": "eq.requested",
                },
                payload={"refund_status": "submission_unknown", "updated_at": datetime.now(timezone.utc).isoformat()},
            )
        return str(refund_status)
    except HTTPException:
        try:
            await admin_supabase_request(
                "rest/v1/billing_transactions",
                method="PATCH",
                params={
                    "environment": f"eq.{environment}",
                    "paddle_transaction_id": f"eq.{transaction['paddle_transaction_id']}",
                    "refund_status": "eq.requested",
                },
                payload={"refund_status": "submission_unknown", "updated_at": datetime.now(timezone.utc).isoformat()},
            )
        except HTTPException:
            pass
        return "submission_unknown"


async def cancel_paddle_subscription(context: AuthContext, *, workspace_id: UUID) -> dict[str, Any]:
    _, organization, _ = await _workspace_billing_context(context, workspace_id)
    subscription = await _current_paddle_subscription(context, organization)
    settings = get_settings()
    if not _paddle_api_configured(settings):
        raise HTTPException(status_code=503, detail="Subscription management is not configured.")
    subscription_id = subscription["billing_subscription_id"]
    status = subscription.get("status")
    if status == "canceled":
        refund_status = None if organization.get("trial_started_at") is None else await _request_full_refund(
            context=context,
            organization_id=str(organization["id"]),
            subscription_id=subscription_id,
            environment=settings.paddle_environment,
        )
        return {"status": "canceled", "refund_status": refund_status, "already_canceled": True}
    if status not in PADDLE_STATUSES:
        raise HTTPException(status_code=409, detail="The subscription cannot be canceled in its current state.")
    if subscription.get("scheduled_cancel_at"):
        refund_status = None if status == "trialing" else await _request_full_refund(
            context=context,
            organization_id=str(organization["id"]),
            subscription_id=subscription_id,
            environment=settings.paddle_environment,
        )
        return {
            "status": status,
            "effective_at": subscription["scheduled_cancel_at"],
            "refund_status": refund_status,
            "already_scheduled": True,
        }

    effective_from = "immediately" if status in {"trialing", "paused", "past_due"} else "next_billing_period"
    updated = await _paddle_api_request(
        f"/subscriptions/{subscription_id}/cancel",
        {"effective_from": effective_from},
        checkout=False,
    )
    scheduled_change = updated.get("scheduled_change")
    effective_at = scheduled_change.get("effective_at") if isinstance(scheduled_change, dict) else None
    if effective_from == "immediately":
        effective_at = updated.get("canceled_at") or datetime.now(timezone.utc).isoformat()
    if not isinstance(effective_at, str):
        effective_at = subscription.get("current_period_end")

    try:
        await admin_supabase_request(
            "rest/v1/subscriptions",
            method="PATCH",
            params={
                "billing_provider": "eq.paddle",
                "billing_subscription_id": f"eq.{subscription_id}",
            },
            payload={
                "status": "canceled" if effective_from == "immediately" else status,
                "scheduled_cancel_at": None if effective_from == "immediately" else effective_at,
                "updated_at": datetime.now(timezone.utc).isoformat(),
            },
        )
    except HTTPException:
        pass

    refund_status = None
    if status != "trialing":
        refund_status = await _request_full_refund(
            context=context,
            organization_id=str(organization["id"]),
            subscription_id=subscription_id,
            environment=settings.paddle_environment,
        )
    return {
        "status": "canceled" if effective_from == "immediately" else status,
        "effective_at": effective_at,
        "refund_status": refund_status,
    }


def verify_paddle_signature(raw_body: bytes, signature_header: str, secret: str, *, now: int | None = None) -> None:
    if not secret or not signature_header:
        raise HTTPException(status_code=401, detail="Billing notification signature is missing.")
    timestamp: str | None = None
    signatures: list[str] = []
    for component in signature_header.split(";"):
        key, separator, value = component.strip().partition("=")
        if not separator:
            continue
        if key == "ts":
            if timestamp is not None:
                raise HTTPException(status_code=401, detail="Billing notification signature is invalid.")
            timestamp = value
        elif key == "h1":
            signatures.append(value)
    if not timestamp or not signatures or not timestamp.isdecimal():
        raise HTTPException(status_code=401, detail="Billing notification signature is invalid.")
    timestamp_value = int(timestamp)
    current_time = int(datetime.now(timezone.utc).timestamp()) if now is None else now
    if abs(current_time - timestamp_value) > PADDLE_SIGNATURE_TOLERANCE_SECONDS:
        raise HTTPException(status_code=401, detail="Billing notification signature has expired.")
    signed_payload = timestamp.encode("ascii") + b":" + raw_body
    expected = hmac.new(secret.encode("utf-8"), signed_payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, supplied) for supplied in signatures):
        raise HTTPException(status_code=401, detail="Billing notification signature is invalid.")


def _webhook_subscription_data(event: dict[str, Any]) -> dict[str, Any] | None:
    event_type = event.get("event_type")
    data = event.get("data")
    if event_type not in PADDLE_SUBSCRIPTION_EVENTS or not isinstance(data, dict):
        return None
    return data


def _webhook_plan_and_price(data: dict[str, Any]) -> tuple[str, str, str, str, bool] | None:
    custom_data = data.get("custom_data")
    if not isinstance(custom_data, dict):
        return None
    organization_id = custom_data.get("sturdy_organization_id")
    try:
        organization_id = str(UUID(organization_id))
    except (ValueError, TypeError, AttributeError):
        return None
    subscription_id = data.get("id")
    if not isinstance(subscription_id, str) or not subscription_id.startswith("sub_"):
        return None
    item_prices: list[str] = []
    items = data.get("items")
    if isinstance(items, list):
        for item in items:
            if not isinstance(item, dict):
                continue
            price = item.get("price")
            price_id = price.get("id") if isinstance(price, dict) else item.get("price_id")
            if isinstance(price_id, str):
                item_prices.append(price_id)
    mapped_prices = [_plan_for_price_id(price_id) for price_id in item_prices]
    mapped_prices = [mapped for mapped in mapped_prices if mapped is not None]
    if len(item_prices) != 1 or len(mapped_prices) != 1:
        return None
    mapped_plan, is_trial_price = mapped_prices[0]
    return organization_id, mapped_plan, subscription_id, item_prices[0], is_trial_price


def _webhook_transaction_data(event: dict[str, Any]) -> dict[str, Any] | None:
    data = event.get("data")
    return data if event.get("event_type") in PADDLE_TRANSACTION_EVENTS and isinstance(data, dict) else None


def _webhook_adjustment_data(event: dict[str, Any]) -> dict[str, Any] | None:
    data = event.get("data")
    return data if event.get("event_type") in PADDLE_ADJUSTMENT_EVENTS and isinstance(data, dict) else None


def _is_paid_transaction(data: dict[str, Any]) -> bool:
    if data.get("status") != "completed":
        return False
    totals = data.get("details")
    totals = totals.get("totals") if isinstance(totals, dict) else None
    amount = totals.get("grand_total") if isinstance(totals, dict) else None
    try:
        return Decimal(str(amount)) > 0
    except (InvalidOperation, ValueError):
        return False


def _organization_id_from_custom_data(data: dict[str, Any]) -> str | None:
    custom_data = data.get("custom_data")
    organization_id = custom_data.get("sturdy_organization_id") if isinstance(custom_data, dict) else None
    try:
        return str(UUID(organization_id))
    except (ValueError, TypeError, AttributeError):
        return None


def _normalize_webhook_result(
    processed: Any,
    *,
    entitlement_updated: bool | None = None,
    transaction_recorded: bool | None = None,
    refund_status_updated: bool | None = None,
) -> dict[str, Any]:
    if isinstance(processed, list) and processed:
        processed = processed[0]
    if isinstance(processed, dict):
        return processed
    if not processed:
        return {"received": True, "duplicate": True}
    result: dict[str, Any] = {"received": True, "processed": True}
    if entitlement_updated is not None:
        result["entitlement_updated"] = entitlement_updated
    if transaction_recorded is not None:
        result["transaction_recorded"] = transaction_recorded
    if refund_status_updated is not None:
        result["refund_status_updated"] = refund_status_updated
    return result


def _webhook_occurred_at(event: dict[str, Any]) -> str | None:
    value = event.get("occurred_at")
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc).isoformat()


async def handle_paddle_webhook(raw_body: bytes, signature_header: str) -> dict[str, Any]:
    settings = get_settings()
    if not _paddle_webhook_ready(settings):
        raise HTTPException(status_code=503, detail=f"{settings.paddle_environment.title()} billing notification configuration is incomplete.")
    verify_paddle_signature(raw_body, signature_header, settings.paddle_webhook_secret)
    try:
        event = json.loads(raw_body)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise HTTPException(status_code=400, detail="Billing notification body is invalid JSON.") from error
    if not isinstance(event, dict):
        raise HTTPException(status_code=400, detail="Billing notification body is invalid.")
    event_id = event.get("event_id")
    event_type = event.get("event_type")
    if not isinstance(event_id, str) or not event_id.startswith("evt_") or not isinstance(event_type, str):
        raise HTTPException(status_code=400, detail="Billing notification event identifiers are invalid.")
    occurred_at = _webhook_occurred_at(event)
    if occurred_at is None:
        raise HTTPException(status_code=400, detail="Billing notification occurred_at must be an RFC 3339 timestamp with a time zone.")

    subscription_data = _webhook_subscription_data(event)
    if subscription_data is not None:
        organization_id: str | None = None
        plan: str | None = None
        subscription_id: str | None = None
        price_id: str | None = None
        customer_id: str | None = None
        status_value: str | None = None
        current_period_end: str | None = None
        trial_ends_at: str | None = None
        scheduled_cancel_at: str | None = None
        trial_started_at: str | None = None
        is_trial_price = False
        execution_limit: int | None = None
        processing_error_code: str | None = None
        plan_details = _webhook_plan_and_price(subscription_data)
        if plan_details is None:
            processing_error_code = f"unmatched_{settings.paddle_environment}_subscription"
        else:
            organization_id, plan, subscription_id, price_id, is_trial_price = plan_details
            raw_status = subscription_data.get("status")
            raw_customer_id = subscription_data.get("customer_id")
            period = subscription_data.get("current_billing_period")
            raw_period_end = period.get("ends_at") if isinstance(period, dict) else None
            raw_trial_ends_at = subscription_data.get("next_billed_at")
            raw_trial_started_at = subscription_data.get("started_at") or subscription_data.get("created_at")
            scheduled_change = subscription_data.get("scheduled_change")
            raw_scheduled_cancel_at = scheduled_change.get("effective_at") if isinstance(scheduled_change, dict) and scheduled_change.get("action") == "cancel" else None
            if raw_status not in PADDLE_STATUSES or not isinstance(raw_customer_id, str) or not raw_customer_id.startswith("ctm_"):
                processing_error_code = "invalid_subscription_fields"
            elif raw_status == "trialing" and (not is_trial_price or not isinstance(raw_trial_ends_at, str)):
                processing_error_code = "invalid_trial_price_or_end"
            else:
                status_value = raw_status
                customer_id = raw_customer_id
                current_period_end = raw_period_end if isinstance(raw_period_end, str) else None
                trial_ends_at = raw_trial_ends_at if isinstance(raw_trial_ends_at, str) else None
                scheduled_cancel_at = raw_scheduled_cancel_at if isinstance(raw_scheduled_cancel_at, str) else None
                trial_started_at = raw_trial_started_at if isinstance(raw_trial_started_at, str) else None
                if settings.paddle_environment == "live":
                    execution_limit = _execution_limits(settings)[plan]

        processed = await admin_supabase_request(
            "rest/v1/rpc/process_paddle_webhook_event",
            method="POST",
            payload={
                "p_event_id": event_id,
                "p_event_type": event_type,
                "p_occurred_at": occurred_at,
                "p_organization_id": organization_id,
                "p_plan": plan,
                "p_subscription_id": subscription_id,
                "p_customer_id": customer_id,
                "p_price_id": price_id,
                "p_status": status_value,
                "p_current_period_end": current_period_end,
                "p_trial_ends_at": trial_ends_at,
                "p_scheduled_cancel_at": scheduled_cancel_at,
                "p_trial_started_at": trial_started_at,
                "p_trial_price": is_trial_price,
                "p_execution_limit": execution_limit,
                "p_error_code": processing_error_code,
            },
        )
        return _normalize_webhook_result(processed, entitlement_updated=processing_error_code is None)

    transaction_data = _webhook_transaction_data(event)
    if transaction_data is not None:
        transaction_id = transaction_data.get("id")
        subscription_id = transaction_data.get("subscription_id")
        paid = _is_paid_transaction(transaction_data)
        organization_id = _organization_id_from_custom_data(transaction_data)
        if paid and isinstance(subscription_id, str) and subscription_id.startswith("sub_") and organization_id is None:
            linked_subscriptions = await admin_supabase_request(
                "rest/v1/subscriptions",
                params={"select": "organization_id", "billing_provider": "eq.paddle", "billing_subscription_id": f"eq.{subscription_id}", "limit": "1"},
            )
            if linked_subscriptions:
                organization_id = str(linked_subscriptions[0].get("organization_id", "")) or None
        if paid and (not isinstance(transaction_id, str) or not transaction_id.startswith("txn_") or not isinstance(subscription_id, str) or not subscription_id.startswith("sub_") or organization_id is None):
            raise HTTPException(status_code=503, detail="A completed payment could not be matched to its Sturdy subscription.")
        currency_code = transaction_data.get("currency_code")
        if not isinstance(currency_code, str) or not re.fullmatch(r"[A-Z]{3}", currency_code):
            currency_code = None
        processed = await admin_supabase_request(
            "rest/v1/rpc/process_paddle_transaction_event",
            method="POST",
            payload={
                "p_event_id": event_id,
                "p_event_type": event_type,
                "p_occurred_at": occurred_at,
                "p_environment": settings.paddle_environment,
                "p_organization_id": organization_id,
                "p_transaction_id": transaction_id,
                "p_subscription_id": subscription_id,
                "p_currency_code": currency_code,
                "p_paid": paid,
                "p_error_code": None,
            },
        )
        return _normalize_webhook_result(processed, transaction_recorded=paid)

    adjustment_data = _webhook_adjustment_data(event)
    if adjustment_data is not None:
        status_value = adjustment_data.get("status")
        action = adjustment_data.get("action")
        if not isinstance(status_value, str):
            status_value = ""
        if not isinstance(action, str):
            action = ""
        transaction_id = adjustment_data.get("transaction_id")
        if not isinstance(transaction_id, str):
            transaction_id = ""
        adjustment_id = adjustment_data.get("id")
        if not isinstance(adjustment_id, str):
            adjustment_id = ""
        processing_error_code = None
        if action == "refund" and (status_value not in {"pending_approval", "approved", "rejected"} or not adjustment_id.startswith("adj_") or not transaction_id.startswith("txn_")):
            processing_error_code = "invalid_refund_adjustment_fields"
        processed = await admin_supabase_request(
            "rest/v1/rpc/process_paddle_adjustment_event",
            method="POST",
            payload={
                "p_event_id": event_id,
                "p_event_type": event_type,
                "p_occurred_at": occurred_at,
                "p_environment": settings.paddle_environment,
                "p_adjustment_id": adjustment_id,
                "p_transaction_id": transaction_id,
                "p_action": action,
                "p_status": status_value,
                "p_error_code": processing_error_code,
            },
        )
        return _normalize_webhook_result(processed, refund_status_updated=processing_error_code is None)

    processed = await admin_supabase_request(
        "rest/v1/rpc/process_paddle_webhook_event",
        method="POST",
        payload={
            "p_event_id": event_id,
            "p_event_type": event_type,
            "p_occurred_at": occurred_at,
            "p_organization_id": None,
            "p_plan": None,
            "p_subscription_id": None,
            "p_customer_id": None,
            "p_price_id": None,
            "p_status": None,
            "p_current_period_end": None,
            "p_trial_ends_at": None,
            "p_scheduled_cancel_at": None,
            "p_trial_started_at": None,
            "p_trial_price": False,
            "p_execution_limit": None,
            "p_error_code": "ignored_event_type",
        },
    )
    return _normalize_webhook_result(processed)