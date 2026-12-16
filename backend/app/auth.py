import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.service_store import admin_supabase_request
from app.supabase_client import supabase_request

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    access_token: str
    user: dict[str, Any]


@dataclass(frozen=True)
class ApiKeyContext:
    organization_id: UUID
    key_id: UUID


async def require_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> AuthContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=401,
            detail="A valid Supabase access token is required.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = await supabase_request("auth/v1/user", credentials.credentials)
    if not isinstance(user, dict) or not user.get("id"):
        raise HTTPException(status_code=401, detail="The access token is invalid or expired.")
    return AuthContext(access_token=credentials.credentials, user=user)


async def require_api_key(
    x_sturdy_api_key: str | None = Header(default=None, alias="X-Sturdy-Api-Key"),
) -> ApiKeyContext:
    if not x_sturdy_api_key or not x_sturdy_api_key.startswith("sturdy_live_") or len(x_sturdy_api_key) > 256:
        raise HTTPException(status_code=401, detail="A valid Sturdy API key is required.")
    key_hash = hashlib.sha256(x_sturdy_api_key.encode("utf-8")).hexdigest()
    rows = await admin_supabase_request(
        "rest/v1/api_keys",
        params={"select": "id,organization_id,last_used_at", "key_hash": f"eq.{key_hash}", "limit": "1"},
    )
    if not rows:
        raise HTTPException(status_code=401, detail="The API key is invalid or has been revoked.")
    key = rows[0]
    try:
        key_id = UUID(key["id"])
        organization_id = UUID(key["organization_id"])
    except (KeyError, TypeError, ValueError) as error:
        raise HTTPException(status_code=401, detail="The API key is invalid or has been revoked.") from error
    last_used_at = key.get("last_used_at")
    refresh_last_used = not last_used_at
    if isinstance(last_used_at, str):
        try:
            previous_use = datetime.fromisoformat(last_used_at.replace("Z", "+00:00"))
            refresh_last_used = datetime.now(timezone.utc) - previous_use > timedelta(minutes=15)
        except ValueError:
            refresh_last_used = True
    if refresh_last_used:
        try:
            await admin_supabase_request(
                "rest/v1/api_keys",
                method="PATCH",
                params={"id": f"eq.{key_id}"},
                payload={"last_used_at": datetime.now(timezone.utc).isoformat()},
            )
        except HTTPException:
            pass
    return ApiKeyContext(organization_id=organization_id, key_id=key_id)