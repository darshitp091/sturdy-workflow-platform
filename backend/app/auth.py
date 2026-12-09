from dataclasses import dataclass
from typing import Any

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.supabase_client import supabase_request

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthContext:
    access_token: str
    user: dict[str, Any]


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