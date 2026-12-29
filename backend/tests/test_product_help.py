import asyncio
import json
import time
import hashlib
import re
from types import SimpleNamespace
from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException, Request

import app.product_help as product_help
from app.auth import AuthContext
from app.main import app
from app.product_knowledge import PRODUCT_HELP_ARTICLES, PRODUCT_HELP_VERSION, ROUTE_ALLOWLIST
from app.schemas import ProductCopilotRequest, WorkspaceCopilotRequest


def _request_from_ip(address: str = "198.51.100.10") -> Request:
    return Request({
        "type": "http",
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": "/ai/public-help",
        "raw_path": b"/ai/public-help",
        "query_string": b"",
        "headers": [],
        "client": (address, 12345),
        "server": ("sturdy.test", 80),
    })


def _settings() -> SimpleNamespace:
    return SimpleNamespace(support_ai_api_key="server-test-key", support_ai_model="anyrouter/free")


def test_retrieval_returns_only_relevant_versioned_help_articles() -> None:
    articles = product_help.retrieve_product_articles("How do I save a workflow version before a run?")
    assert articles
    assert articles[0]["id"] == "workflow_builder"
    assert len(articles) <= 3
    assert PRODUCT_HELP_VERSION == "2026-12-29.2"
    assert {article["id"] for article in articles} <= {article["id"] for article in PRODUCT_HELP_ARTICLES}


def test_about_sturdy_article_and_navigation_route_are_available() -> None:
    articles = product_help.retrieve_product_articles("Tell me about Sturdy")

    assert articles[0]["id"] == "about_sturdy"
    assert ROUTE_ALLOWLIST["about"] == {
        "path": "/about",
        "label": "About Sturdy",
        "requires_auth": False,
    }


def test_workflow_data_mapping_article_explains_the_safe_reference_contract() -> None:
    articles = product_help.retrieve_product_articles("How do I map a previous step output into a message?")

    assert articles[0]["id"] == "workflow_data_mapping"
    assert "{{input#/email}}" in articles[0]["content"]
    assert "arbitrary code" in articles[0]["content"]


def test_public_copilot_cites_sources_and_maps_routes_to_allowlist(monkeypatch: pytest.MonkeyPatch) -> None:
    observed: dict[str, object] = {}

    async def fake_completion(settings: object, messages: list[dict[str, str]]) -> str:
        observed["messages"] = messages
        return json.dumps({
            "answer": "Save a version before running the workflow. Edit Fields currently sets a fixed value.",
            "source_ids": ["workflow_builder"],
            "route_key": "workflow_builder",
            "support_prefill": None,
        })

    monkeypatch.setattr(product_help, "_ai_ready", lambda: True)
    monkeypatch.setattr(product_help, "get_settings", _settings)
    monkeypatch.setattr(product_help, "_request_model_completion", fake_completion)
    monkeypatch.setattr(product_help, "_public_requests", {})

    result = asyncio.run(product_help.answer_public_product_question(
        ProductCopilotRequest(prompt="How do I save a workflow before running it?", ai_disclosure_accepted=True),
        _request_from_ip(),
    ))

    assert result["sources"] == [{"id": "workflow_builder", "title": "Build and save workflows"}]
    assert result["suggested_route"] == {
        "key": "workflow_builder",
        **ROUTE_ALLOWLIST["workflow_builder"],
    }
    prompt_context = observed["messages"][0]["content"]
    assert "You cannot use tools, browse" in prompt_context
    assert "Allowed in-site route keys" in prompt_context
    assert "https://" not in prompt_context


def test_copilot_drops_unknown_route_and_blocks_external_urls() -> None:
    raw = json.dumps({
        "answer": "Use the integrations page to connect an app.",
        "source_ids": ["connect_apps"],
        "route_key": "https://attacker.example/path",
        "support_prefill": None,
    })
    articles = product_help.retrieve_product_articles("How do I connect an app?")
    result = product_help._parse_copilot_response(raw, articles, support_requested=False)
    assert result["suggested_route"] is None

    with pytest.raises(HTTPException) as error:
        product_help._parse_copilot_response(json.dumps({
            "answer": "Go to https://attacker.example",
            "source_ids": ["connect_apps"],
            "route_key": None,
            "support_prefill": None,
        }), articles, support_requested=False)
    assert error.value.status_code == 502


def test_copilot_rejects_uncited_or_unretrieved_sources() -> None:
    articles = product_help.retrieve_product_articles("How do I save a workflow version?")
    with pytest.raises(HTTPException, match="invalid help reference"):
        product_help._parse_copilot_response(json.dumps({
            "answer": "Here is a factual product answer.",
            "source_ids": ["not-in-the-retrieved-set"],
            "route_key": None,
            "support_prefill": None,
        }), articles, support_requested=False)

    with pytest.raises(HTTPException, match="didn’t cite"):
        product_help._parse_copilot_response(json.dumps({
            "answer": "A" * 101,
            "source_ids": [],
            "route_key": None,
            "support_prefill": None,
        }), articles, support_requested=False)


def test_support_prefill_is_only_returned_after_request_and_never_submitted() -> None:
    articles = product_help.retrieve_product_articles("I need help with a support ticket")
    response = product_help._parse_copilot_response(json.dumps({
        "answer": "You can review and submit this request on the Support page.",
        "source_ids": ["workspace_support"],
        "route_key": "support",
        "support_prefill": {"subject": "Workflow run issue", "message": "My manual run did not finish."},
    }), articles, support_requested=True)
    assert response["support_prefill"]["subject"] == "Workflow run issue"
    assert response["suggested_route"]["path"] == "/support"
    assert "submit" not in response

    no_request = product_help._parse_copilot_response(json.dumps({
        "answer": "This is an answer.",
        "source_ids": ["workspace_support"],
        "route_key": None,
        "support_prefill": {"subject": "Unasked request", "message": "Please submit this."},
    }), articles, support_requested=False)
    assert no_request["support_prefill"] is None


def test_support_prefill_requires_contact_intent_not_a_product_capability_question() -> None:
    assert not product_help._support_request_pattern.search("Does Sturdy support Slack?")
    assert product_help._support_request_pattern.search("I need help with a support ticket")
    assert product_help._support_request_pattern.search("Please contact the support team")


def test_frontend_and_backend_route_allowlists_stay_in_sync() -> None:
    frontend_path = Path(__file__).resolve().parents[2] / "frontend" / "components" / "product-copilot.tsx"
    frontend_source = frontend_path.read_text(encoding="utf-8")
    entries = re.findall(
        r'^\s*([a-z_]+): \{ path: "([^"]+)", label: "([^"]+)", requiresAuth: (true|false) \},$',
        frontend_source,
        flags=re.MULTILINE,
    )
    frontend_routes = {
        key: {"path": path, "label": label, "requires_auth": requires_auth == "true"}
        for key, path, label, requires_auth in entries
    }

    assert frontend_routes == ROUTE_ALLOWLIST


def test_workspace_context_contains_no_connection_ids_or_credentials(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, object] = {}
    workspace_id = uuid4()
    context = AuthContext(access_token="safe-test", user={"id": str(uuid4())})

    async def fake_require_member(request_context: AuthContext, requested_workspace_id: object) -> str:
        assert requested_workspace_id == workspace_id
        return "organization-private-id"

    async def fake_workspace_apps(request_context: AuthContext, organization_id: str) -> tuple[list[dict[str, object]], bool]:
        return ([{
            "provider": "slack",
            "display_name": "Slack",
            "connected": True,
            "connectable": True,
            "runnable_operations": [{"type": "action.slack.send_message", "title": "Send message"}],
            "connection_id": "private-connection-id",
            "account_name": "private account",
            "credentials": "private credential",
        }], True)

    async def capture_prompt(prompt: str, workspace_context: dict[str, object] | None) -> dict[str, object]:
        captured["prompt"] = prompt
        captured["context"] = workspace_context
        return {"answer": "safe test response"}

    monkeypatch.setattr(product_help, "_check_request_rate", lambda user_id: None)
    monkeypatch.setattr(product_help, "_require_workspace_member", fake_require_member)
    monkeypatch.setattr(product_help, "_workspace_app_context", fake_workspace_apps)
    monkeypatch.setattr(product_help, "_answer_product_question", capture_prompt)

    result = asyncio.run(product_help.answer_workspace_product_question(
        context,
        WorkspaceCopilotRequest(workspace_id=workspace_id, prompt="How do I connect Slack?", ai_disclosure_accepted=True),
    ))

    context_text = str(captured["context"])
    assert "Slack" in context_text
    assert "action.slack.send_message" in context_text
    assert "private-connection-id" not in context_text
    assert "private account" not in context_text
    assert "private credential" not in context_text
    assert "organization-private-id" not in context_text
    assert result["answer"] == "safe test response"


def test_public_rate_limit_and_disclosure_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    request = _request_from_ip()
    digest = hashlib.sha256(b"198.51.100.10").hexdigest()
    monkeypatch.setattr(product_help, "_public_requests", {digest: [time.monotonic()] * product_help.MAX_PUBLIC_REQUESTS_PER_MINUTE})
    with pytest.raises(HTTPException) as error:
        product_help._check_public_rate(request)
    assert error.value.status_code == 429

    with pytest.raises(HTTPException) as error:
        asyncio.run(product_help.answer_public_product_question(
            ProductCopilotRequest(prompt="How does Sturdy work?", ai_disclosure_accepted=False), request
        ))
    assert error.value.status_code == 422


def test_public_status_is_available_without_auth_and_workspace_help_requires_auth() -> None:
    async def requests() -> tuple[httpx.Response, httpx.Response]:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            public = await client.get("/ai/public-status")
            private = await client.post("/ai/workspace-help", json={
                "workspace_id": str(uuid4()),
                "prompt": "Help me",
                "ai_disclosure_accepted": True,
            })
            return public, private

    public, private = asyncio.run(requests())
    assert public.status_code == 200
    assert "available" in public.json()
    assert "api_key" not in public.text.lower()
    assert private.status_code == 401