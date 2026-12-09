from typing import Any

import httpx
from fastapi import HTTPException

from app.config import get_settings


async def supabase_request(
    path: str,
    access_token: str,
    *,
    method: str = "GET",
    params: dict[str, str] | None = None,
    payload: dict[str, Any] | None = None,
    prefer: str | None = None,
) -> Any:
    settings = get_settings()
    if not settings.supabase_configured:
        raise HTTPException(
            status_code=503,
            detail="Supabase is not configured. Set SUPABASE_URL and SUPABASE_ANON_KEY.",
        )

    headers = {
        "apikey": settings.supabase_anon_key,
        "Authorization": f"Bearer {access_token}",
    }
    if prefer:
        headers["Prefer"] = prefer

    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.request(
                method,
                f"{settings.supabase_url}/{path.lstrip('/')}",
                headers=headers,
                params=params,
                json=payload,
            )
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="Supabase request timed out.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="Supabase is unavailable.") from error

    if response.status_code >= 400:
        if path.startswith("auth/"):
            raise HTTPException(status_code=401, detail="The access token is invalid or expired.")
        if response.status_code == 404:
            raise HTTPException(status_code=404, detail="The requested record was not found.")
        if response.status_code == 409:
            raise HTTPException(status_code=409, detail="The record conflicts with existing data.")
        if response.status_code in {400, 403, 422}:
            raise HTTPException(status_code=422, detail="Supabase rejected the supplied data.")
        raise HTTPException(status_code=502, detail="Supabase could not complete the request.")

    if not response.content:
        return None
    try:
        return response.json()
    except ValueError as error:
        raise HTTPException(status_code=502, detail="Supabase returned an invalid response.") from error