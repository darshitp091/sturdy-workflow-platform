from typing import Any

import httpx
from fastapi import HTTPException

from app.config import get_settings


async def admin_supabase_request(
    path: str,
    *,
    method: str = "GET",
    params: dict[str, str] | None = None,
    payload: Any = None,
    prefer: str | None = None,
) -> Any:
    settings = get_settings()
    if not settings.supabase_url or not settings.supabase_service_role_key:
        raise HTTPException(status_code=503, detail="Administrative database access is not configured.")
    headers = {
        "apikey": settings.supabase_service_role_key,
        "Authorization": f"Bearer {settings.supabase_service_role_key}",
    }
    if prefer:
        headers["Prefer"] = prefer
    try:
        async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
            response = await client.request(
                method,
                f"{settings.supabase_url.rstrip('/')}/{path.lstrip('/')}",
                params=params,
                json=payload,
                headers=headers,
            )
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="Administrative database request timed out.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="Administrative database is unavailable.") from error
    if response.status_code >= 400:
        raise HTTPException(status_code=502, detail="Administrative database request failed.")
    if not response.content:
        return None
    try:
        return response.json()
    except ValueError as error:
        raise HTTPException(status_code=502, detail="Administrative database returned invalid JSON.") from error