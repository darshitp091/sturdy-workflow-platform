import json
import re
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator
from urllib.parse import quote, urlsplit
from uuid import UUID

import httpx
from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from redis.asyncio import Redis
from redis.exceptions import RedisError
from starlette.responses import JSONResponse

from app.config import get_settings
from app.egress_security import MAX_GRANT_BYTES, config_digest, verify_execution_grant
from app.telemetry import init_sentry
from worker.runner import PROVIDER_OPERATIONS, validate_provider_config

MAX_PROXY_REQUEST_BYTES = 1024 * 1024
MAX_PROVIDER_RESPONSE_BYTES = 1024 * 1024
NANGO_API_HOST = "api.nango.dev"
SLACK_CHANNEL_PATTERN = re.compile(r"[A-Z0-9]{2,80}")
GOOGLE_SHEET_ID_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,200}")
GOOGLE_RANGE_PATTERN = re.compile(r"[A-Za-z0-9_ !:$'.,-]{1,200}")

egress_redis: Redis | None = None


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    global egress_redis
    redis_client = Redis.from_url(get_settings().redis_url, decode_responses=True)
    egress_redis = redis_client
    try:
        yield
    finally:
        await redis_client.aclose()
        egress_redis = None


init_sentry("egress-proxy")
app = FastAPI(title="Sturdy restricted egress proxy", docs_url=None, redoc_url=None, lifespan=lifespan)


class OperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    node_id: UUID
    node_type: str = Field(min_length=1, max_length=120)
    config: dict[str, Any]


@app.middleware("http")
async def limit_request_size(request: Request, call_next: Any) -> Any:
    content_length = request.headers.get("content-length")
    if content_length and content_length.isdecimal() and int(content_length) > MAX_PROXY_REQUEST_BYTES:
        return JSONResponse(status_code=413, content={"detail": "Provider request exceeds the configured limit."})
    return await call_next(request)


@app.get("/health")
async def health() -> dict[str, str]:
    if egress_redis is None:
        raise HTTPException(status_code=503, detail="Replay protection is unavailable.")
    try:
        await egress_redis.ping()
    except RedisError as error:
        raise HTTPException(status_code=503, detail="Replay protection is unavailable.") from error
    return {"status": "ok"}


def _nango_request_details(
    node_type: str,
    config: dict[str, Any],
    integration_id: str,
    connection_id: str,
) -> tuple[str, dict[str, str], dict[str, str], dict[str, Any]]:
    if node_type == "action.google_sheets.append_row":
        spreadsheet_id = config["spreadsheet_id"]
        sheet_range = config["range"]
        if not GOOGLE_SHEET_ID_PATTERN.fullmatch(spreadsheet_id) or not GOOGLE_RANGE_PATTERN.fullmatch(sheet_range):
            raise HTTPException(status_code=400, detail="Google Sheets operation settings are invalid.")
        encoded_range = quote(sheet_range, safe="!:$'.,-_")
        endpoint = (
            f"/proxy/v4/spreadsheets/{quote(spreadsheet_id, safe='')}/values/"
            f"{encoded_range}:append"
        )
        params = {"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"}
        payload = {"values": [config["values"]]}
    elif node_type == "action.slack.send_message":
        channel = config["channel"]
        text = config["text"]
        if not SLACK_CHANNEL_PATTERN.fullmatch(channel) or not text.strip() or len(text) > 10000:
            raise HTTPException(status_code=400, detail="Slack operation settings are invalid.")
        endpoint = "/proxy/api/chat.postMessage"
        params = {}
        payload = {"channel": channel, "text": text}
    else:
        raise HTTPException(status_code=403, detail="This provider operation is not allowed.")

    provider = PROVIDER_OPERATIONS[node_type]["provider"]
    headers = {
        "Authorization": f"Bearer {get_settings().nango_api_key}",
        "Connection-Id": connection_id,
        "Provider-Config-Key": integration_id,
        "Accept": "application/json",
    }
    if provider not in {"google-sheet", "slack"}:
        raise HTTPException(status_code=403, detail="This provider is not allowed through the proxy.")
    return endpoint, headers, params, payload


async def _call_nango_proxy(
    endpoint: str,
    headers: dict[str, str],
    params: dict[str, str],
    payload: dict[str, Any],
) -> dict[str, Any]:
    settings = get_settings()
    if not settings.nango_api_key:
        raise HTTPException(status_code=503, detail="Provider execution is not configured.")
    api_base_url = _validated_nango_api_base_url(settings.nango_api_url)
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(connect=5, read=20, write=5, pool=5),
            follow_redirects=False,
            trust_env=False,
        ) as client:
            async with client.stream(
                "POST",
                f"{api_base_url}{endpoint}",
                params=params,
                headers=headers,
                json=payload,
            ) as response:
                if response.status_code >= 400:
                    raise HTTPException(status_code=502, detail=f"Nango provider request failed (HTTP {response.status_code}).")
                result = bytearray()
                async for chunk in response.aiter_bytes():
                    result.extend(chunk)
                    if len(result) > MAX_PROVIDER_RESPONSE_BYTES:
                        raise HTTPException(status_code=502, detail="Provider response exceeds the configured limit.")
    except httpx.TimeoutException as error:
        raise HTTPException(status_code=504, detail="The provider request timed out.") from error
    except httpx.RequestError as error:
        raise HTTPException(status_code=502, detail="The provider request could not be completed.") from error

    try:
        result_json = json.loads(result)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise HTTPException(status_code=502, detail="Nango returned an invalid provider response.") from error
    if not isinstance(result_json, dict):
        raise HTTPException(status_code=502, detail="Nango returned an invalid provider response.")
    return result_json


def _validated_nango_api_base_url(value: str) -> str:
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError:
        parsed = None
        port = None
    if (
        parsed is None
        or parsed.scheme != "https"
        or parsed.hostname != NANGO_API_HOST
        or port not in {None, 443}
        or parsed.username is not None
        or parsed.password is not None
        or parsed.path not in {"", "/"}
        or parsed.query
        or parsed.fragment
    ):
        raise HTTPException(status_code=503, detail="Provider execution is not configured.")
    return f"https://{NANGO_API_HOST}"


@app.post("/v1/operations")
async def execute_provider_operation(
    operation: OperationRequest,
    execution_grant: str = Header(alias="X-Sturdy-Execution-Grant", min_length=16, max_length=MAX_GRANT_BYTES),
) -> dict[str, Any]:
    settings = get_settings()
    try:
        grant = verify_execution_grant(execution_grant, settings.egress_proxy_signing_key)
    except ValueError as error:
        raise HTTPException(status_code=403, detail="Execution grant is invalid or expired.") from error

    node_id = str(operation.node_id)
    authorized = [item for item in grant["operations"] if isinstance(item, dict) and item.get("node_id") == node_id]
    if len(authorized) != 1:
        raise HTTPException(status_code=403, detail="This node is not authorized to call the provider proxy.")
    node_grant = authorized[0]
    if node_grant.get("node_type") != operation.node_type or node_grant.get("config_sha256") != config_digest(operation.config):
        raise HTTPException(status_code=403, detail="Provider operation settings do not match the execution grant.")
    try:
        validate_provider_config(operation.node_type, operation.config)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    expected_operation = PROVIDER_OPERATIONS.get(operation.node_type)
    if (
        expected_operation is None
        or node_grant.get("provider") != expected_operation["provider"]
        or not isinstance(node_grant.get("integration_id"), str)
        or not isinstance(node_grant.get("connection_id"), str)
    ):
        raise HTTPException(status_code=403, detail="This provider operation is not authorized.")

    if egress_redis is None:
        raise HTTPException(status_code=503, detail="Replay protection is unavailable.")
    grant_ttl = grant["exp"] - int(time.time())
    if grant_ttl <= 0:
        raise HTTPException(status_code=403, detail="Execution grant is invalid or expired.")
    replay_key = f"sturdy:egress:used:{grant['execution_id']}:{node_id}"
    try:
        claimed = await egress_redis.set(replay_key, "1", nx=True, ex=grant_ttl)
    except RedisError as error:
        raise HTTPException(status_code=503, detail="Replay protection is unavailable.") from error
    if not claimed:
        raise HTTPException(status_code=409, detail="This provider operation has already been used for the execution.")

    endpoint, headers, params, payload = _nango_request_details(
        operation.node_type,
        operation.config,
        node_grant["integration_id"],
        node_grant["connection_id"],
    )
    result = await _call_nango_proxy(endpoint, headers, params, payload)
    if operation.node_type == "action.slack.send_message" and result.get("ok") is False:
        raise HTTPException(status_code=502, detail="Slack did not accept the message.")
    return {"output": result}