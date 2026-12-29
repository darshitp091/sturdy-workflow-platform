"""Exercise workflow editing and run navigation against mocked API responses."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


WORKFLOW_ID = "test-workflow"
INTEGRATIONS_WORKSPACE_ID = "integration-workspace"
TRIGGER_ID = "manual-trigger"
ACTION_ID = "set-value"
EXECUTION_ID = "test-execution-0001"
CREATED_AT = "2026-12-10T12:00:00+00:00"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:3000", help="Running frontend URL.")
    parser.add_argument("--supabase-url", help="Supabase URL used by the local frontend; only its project reference is used.")
    parser.add_argument("--api-origin", help="API origin to intercept; defaults to NEXT_PUBLIC_API_URL or localhost:8000.")
    return parser.parse_args()


def configured_supabase_url(override: str | None) -> str:
    if override:
        return override
    environment_url = os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
    if environment_url:
        return environment_url

    env_file = Path(__file__).resolve().parents[1] / ".env.local"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            match = re.match(r"\s*NEXT_PUBLIC_SUPABASE_URL\s*=\s*(.*?)\s*$", line)
            if match:
                return match.group(1).strip("\"'")
    return "http://127.0.0.1:54321"


def configured_api_origin(override: str | None) -> str:
    if override:
        return override
    environment_url = os.environ.get("NEXT_PUBLIC_API_URL")
    if environment_url:
        return environment_url

    env_file = Path(__file__).resolve().parents[1] / ".env.local"
    if env_file.is_file():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            match = re.match(r"\s*NEXT_PUBLIC_API_URL\s*=\s*(.*?)\s*$", line)
            if match:
                return match.group(1).strip("\"'")
    return "http://127.0.0.1:8000"


def run_browser_checks(base_url: str, supabase_url: str, api_origin: str) -> None:
    hostname = urlsplit(supabase_url).hostname
    if not hostname:
        raise ValueError("The Supabase URL must include a hostname.")
    user = {
        "id": "d01d9d35-4c44-4c89-9d6f-587a90335b0a",
        "aud": "authenticated",
        "role": "authenticated",
        "email": "canvas-test@example.com",
        "app_metadata": {"provider": "email", "providers": ["email"]},
        "user_metadata": {},
        "created_at": CREATED_AT,
    }
    definition = {
        "nodes": [
            {"id": TRIGGER_ID, "type": "trigger.manual", "config": {"label": "When I run this"}, "position_x": 120, "position_y": 150},
            {"id": ACTION_ID, "type": "action.set", "config": {"label": "Set a value", "value": "Initial value"}, "position_x": 450, "position_y": 150},
        ],
        "connections": [{"source": TRIGGER_ID, "target": ACTION_ID}],
    }
    versions = [{"id": "version-1", "version_number": 1, "created_at": CREATED_AT}]
    current_version_id = "version-1"
    workflow_name = "Canvas test workflow"
    stored_definition = json.loads(json.dumps(definition))
    workflow_deleted = False
    workflow_delete_requests: list[str] = []
    ai_available = False
    ai_status_failures = 1
    ai_draft_requests = 0
    ai_draft_failures = 1
    ai_empty_draft_failures = 1
    ai_defer_next = False
    ai_multiround_clarification = False
    ai_clarification_round = 0
    ai_draft_prompts: list[str] = []
    ai_pending_route: object | None = None
    ai_workflow: dict[str, object] | None = None
    ai_versions: list[dict[str, object]] = []
    ai_stored_definition: dict[str, object] = {"nodes": [], "connections": []}
    workflow_creation_requests = 0
    ai_copilot_requests = 0
    ai_copilot_defer_next = False
    ai_copilot_pending_route: object | None = None
    public_copilot_requests = 0
    support_ticket_posts = 0
    execution_requests = 0
    execution_status = "succeeded"
    integration_connections: list[dict[str, object]] = []
    nango_session_requests = 0
    connection_saves: list[dict[str, object]] = []
    disconnect_requests: list[str] = []
    connect_ui_attempts = 0
    mocked_api_requests: list[str] = []
    support_ticket: dict[str, object] | None = None
    support_messages: list[dict[str, object]] = []
    api_key_records: list[dict[str, object]] = []
    pending_invitations: list[dict[str, object]] = []

    def workflow_payload() -> dict[str, object]:
        return {
            "id": WORKFLOW_ID,
            "workspace_id": "workspace-test",
            "organization_id": "organization-test",
            "name": workflow_name,
            "status": "active",
            "current_version_id": current_version_id,
            "created_at": CREATED_AT,
            "updated_at": CREATED_AT,
            "current_version": {
                "definition": stored_definition,
                "version_number": versions[0]["version_number"],
            },
        }

    def secondary_workflow_payload() -> dict[str, object]:
        workflow = workflow_payload()
        workflow.update({
            "id": "other-organization-workflow",
            "workspace_id": "other-workspace",
            "organization_id": "organization-other",
            "name": "Member organization workflow",
        })
        return workflow

    def fulfill(route: object, data: object, status: int = 200) -> None:
        route.fulfill(  # type: ignore[attr-defined]
            status=status,
            content_type="application/json",
            headers={
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "Authorization, Content-Type, X-Sturdy-Api-Key",
                "Access-Control-Allow-Methods": "GET, PATCH, POST, DELETE, OPTIONS",
            },
            body=json.dumps(data),
        )

    def mock_api(route: object) -> None:
        nonlocal current_version_id, workflow_name, stored_definition, execution_requests, execution_status
        nonlocal nango_session_requests
        nonlocal support_ticket
        nonlocal workflow_deleted
        nonlocal ai_available, ai_status_failures, ai_draft_requests, ai_draft_failures, ai_empty_draft_failures, ai_defer_next, ai_multiround_clarification, ai_clarification_round, ai_draft_prompts, ai_pending_route, ai_workflow, ai_versions, ai_stored_definition, workflow_creation_requests, ai_copilot_requests, ai_copilot_defer_next, ai_copilot_pending_route, public_copilot_requests, support_ticket_posts
        request = route.request  # type: ignore[attr-defined]
        if request.resource_type == "document":
            route.continue_()  # type: ignore[attr-defined]
            return
        if request.method == "OPTIONS":
            route.fulfill(  # type: ignore[attr-defined]
                status=204,
                headers={
                    "Access-Control-Allow-Origin": "*",
                    "Access-Control-Allow-Headers": "Authorization, Content-Type",
                    "Access-Control-Allow-Methods": "GET, PATCH, POST, DELETE, OPTIONS",
                },
            )
            return

        path = urlsplit(request.url).path.rstrip("/")
        mocked_api_requests.append(f"{request.method} {path}")
        if path == "/organizations" and request.method == "GET":
            fulfill(route, [{"id": "organization-test", "name": "Test organization", "plan": "trial", "trial_ends_at": "2026-12-20T00:00:00Z"}])
        elif path == "/organizations/invitations/accept" and request.method == "POST":
            fulfill(route, {"accepted": 0})
        elif path == "/organizations/organization-test" and request.method == "PATCH":
            fulfill(route, {"id": "organization-test", "name": request.post_data_json["name"], "plan": "trial", "trial_ends_at": "2026-12-20T00:00:00Z"})
        elif path == "/organizations/organization-test/members" and request.method == "GET":
            fulfill(route, {"members": [{"user_id": "user-test", "email": "canvas-test@example.com", "role": "owner", "created_at": CREATED_AT}], "invitations": pending_invitations.copy(), "role": "owner"})
        elif path == "/organizations/organization-other/members" and request.method == "GET":
            fulfill(route, {"members": [{"user_id": "other-user", "email": "member@example.com", "role": "member", "created_at": CREATED_AT}], "invitations": [], "role": "member"})
        elif path == "/organizations/organization-test/invitations" and request.method == "POST":
            payload = request.post_data_json
            invitation = {"id": f"invite-{len(pending_invitations) + 1}", "email": payload["email"], "role": payload["role"], "created_at": CREATED_AT, "expires_at": "2026-12-22T00:00:00Z"}
            pending_invitations.append(invitation)
            fulfill(route, invitation, status=201)
        elif path.startswith("/organizations/organization-test/invitations/") and request.method == "DELETE":
            invitation_id = path.rsplit("/", 1)[-1]
            pending_invitations[:] = [invitation for invitation in pending_invitations if invitation["id"] != invitation_id]
            route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*"})  # type: ignore[attr-defined]
        elif path == "/organizations/organization-test/notification-preferences" and request.method == "GET":
            fulfill(route, {"workflow_failure_emails": True, "support_update_emails": True, "updated_at": None})
        elif path == "/organizations/organization-test/notification-preferences" and request.method == "PUT":
            fulfill(route, {**request.post_data_json, "updated_at": CREATED_AT})
        elif path == "/organizations/organization-test/api-keys" and request.method == "GET":
            fulfill(route, api_key_records.copy())
        elif path == "/organizations/organization-test/api-keys" and request.method == "POST":
            payload = request.post_data_json
            key = {"id": f"api-key-{len(api_key_records) + 1}", "name": payload["name"], "key_prefix": "sturdy_live_", "key_suffix": "9xQ2", "created_at": CREATED_AT, "last_used_at": None}
            api_key_records.insert(0, key)
            fulfill(route, {**key, "key": "sturdy_live_test-key-shown-once"}, status=201)
        elif path.startswith("/organizations/organization-test/api-keys/") and request.method == "DELETE":
            key_id = path.rsplit("/", 1)[-1]
            api_key_records[:] = [key for key in api_key_records if key["id"] != key_id]
            route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*"})  # type: ignore[attr-defined]
        elif path == "/workspaces" and request.method == "GET":
            fulfill(route, [
                {"id": INTEGRATIONS_WORKSPACE_ID, "organization_id": "organization-test", "name": "Test workspace"},
                {"id": "other-workspace", "organization_id": "organization-other", "name": "Member workspace"},
            ])
        elif path == "/workflows" and request.method == "GET":
            fulfill(route, [] if workflow_deleted else [workflow_payload(), secondary_workflow_payload()])
        elif path == "/workflows" and request.method == "POST":
            workflow_creation_requests += 1
            created_definition = request.post_data_json["definition"]
            ai_stored_definition = created_definition
            ai_versions = [{"id": "ai-version-1", "version_number": 1, "created_at": CREATED_AT, "definition": created_definition}]
            ai_workflow = {
                "id": "ai-draft-workflow",
                "workspace_id": INTEGRATIONS_WORKSPACE_ID,
                "organization_id": "organization-test",
                "name": request.post_data_json["name"],
                "status": "inactive",
                "current_version_id": "ai-version-1",
                "created_at": CREATED_AT,
                "updated_at": CREATED_AT,
                "current_version": ai_versions[0],
            }
            fulfill(route, ai_workflow, status=201)
        elif path == f"/workflows/{WORKFLOW_ID}" and request.method == "DELETE":
            workflow_deleted = True
            workflow_delete_requests.append(path)
            route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*"})  # type: ignore[attr-defined]
        elif path == "/executions" and request.method == "GET":
            fulfill(route, [{"id": EXECUTION_ID, "workflow_id": WORKFLOW_ID, "status": execution_status, "started_at": CREATED_AT, "finished_at": CREATED_AT}])
        elif path == "/integrations/catalog" and request.method == "GET":
            fulfill(route, [
                {
                    "provider": "slack",
                    "display_name": "Slack",
                    "logo_url": "https://app.nango.dev/images/template-logos/slack.svg",
                    "categories": ["communication"],
                    "auth_mode": "OAUTH2",
                    "integrations": [{"id": "slack-test", "display_name": "Sturdy Slack"}],
                    "connectable": True,
                    "workflow_ready": True,
                    "registered_operations": [{"type": "action.slack.send_message", "title": "Send a message"}],
                    "runnable_operations": [{"type": "action.slack.send_message", "title": "Send a message"}],
                },
                {
                    "provider": "notion",
                    "display_name": "Notion",
                    "categories": ["productivity"],
                    "auth_mode": "OAUTH2",
                    "integrations": [],
                    "connectable": False,
                    "workflow_ready": False,
                    "registered_operations": [],
                    "runnable_operations": [],
                },
                {
                    "provider": "google-mail",
                    "display_name": "Gmail",
                    "categories": ["email"],
                    "auth_mode": "OAUTH2",
                    "integrations": [],
                    "connectable": False,
                    "workflow_ready": False,
                    "registered_operations": [],
                    "runnable_operations": [],
                },
                {
                    "provider": "google-sheet",
                    "display_name": "Google Sheets",
                    "logo_url": "https://app.nango.dev/images/template-logos/google-sheet.svg",
                    "categories": ["productivity"],
                    "auth_mode": "OAUTH2",
                    "integrations": [{"id": "sheets-workspace", "display_name": "Sturdy Sheets"}],
                    "connectable": True,
                    "workflow_ready": False,
                    "registered_operations": [{"type": "action.google_sheets.append_row", "title": "Append row"}],
                    "runnable_operations": [],
                },
                {
                    "provider": "linear",
                    "display_name": "Linear",
                    "logo_url": "https://app.nango.dev/images/template-logos/linear.svg",
                    "categories": ["project_management"],
                    "auth_mode": "OAUTH2",
                    "integrations": [{"id": "linear-workspace", "display_name": "Sturdy Linear"}],
                    "connectable": True,
                    "workflow_ready": False,
                    "registered_operations": [],
                    "runnable_operations": [],
                },
            ])
        elif path == "/integrations/connections" and request.method == "GET":
            fulfill(route, {"connections": integration_connections.copy(), "can_manage": True})
        elif path == "/workflow/capabilities" and request.method == "GET":
            fulfill(route, {
                "manifest_version": "node-contracts-v3",
                "catalog_available": True,
                "nodes": [
                    {
                        "type": "trigger.manual",
                        "title": "Manual Trigger",
                        "provider": None,
                        "operation": "manual",
                        "input_ports": [],
                        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
                        "required_output_ports": [],
                        "required_fields": [],
                        "connection_required": False,
                        "ai_config_fields": [],
                        "data_mapping_fields": [],
                        "supports_dynamic_data_mapping": False,
                        "output_data_description": "The JSON payload supplied when the workflow starts; its shape is user-defined.",
                        "config_schema": {"label": {"type": "string", "required": False}},
                        "connectable": False,
                        "workflow_ready": True,
                        "ai_eligible": True,
                        "availability": "live",
                    },
                    {
                        "type": "action.set",
                        "title": "Edit Fields",
                        "provider": None,
                        "operation": "set_value",
                        "input_ports": [{"name": "in", "data_type": "json", "max_connections": 1}],
                        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
                        "required_output_ports": [],
                        "required_fields": [],
                        "connection_required": False,
                        "ai_config_fields": ["value"],
                        "data_mapping_fields": ["value"],
                        "supports_dynamic_data_mapping": True,
                        "output_data_description": "An object with one value property containing the configured value.",
                        "config_schema": {"label": {"type": "string", "required": False}, "value": {"type": "json", "required": False}},
                        "connectable": False,
                        "workflow_ready": True,
                        "ai_eligible": True,
                        "availability": "live",
                    },
                    {
                        "type": "action.slack.send_message",
                        "title": "Send message",
                        "provider": "slack",
                        "operation": "send_message",
                        "input_ports": [{"name": "in", "data_type": "json", "max_connections": 1}],
                        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
                        "required_output_ports": [],
                        "required_fields": ["channel", "text"],
                        "connection_required": True,
                        "ai_config_fields": ["text"],
                        "data_mapping_fields": ["text"],
                        "supports_dynamic_data_mapping": True,
                        "output_data_description": "A provider-defined JSON response; its field names are not declared by Sturdy, so do not assume an output path.",
                        "config_schema": {"label": {"type": "string", "required": False}, "channel": {"type": "string", "required": True}, "text": {"type": "string", "required": True}},
                        "connectable": True,
                        "workflow_ready": True,
                        "ai_eligible": True,
                        "availability": "needs_connection",
                    },
                    {
                        "type": "action.google_sheets.append_row",
                        "title": "Append row",
                        "provider": "google-sheet",
                        "operation": "append_row",
                        "input_ports": [{"name": "in", "data_type": "json", "max_connections": 1}],
                        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
                        "required_output_ports": [],
                        "required_fields": ["spreadsheet_id", "range", "values"],
                        "connection_required": True,
                        "ai_config_fields": ["values"],
                        "data_mapping_fields": ["values"],
                        "supports_dynamic_data_mapping": True,
                        "output_data_description": "A provider-defined JSON response; its field names are not declared by Sturdy, so do not assume an output path.",
                        "config_schema": {"label": {"type": "string", "required": False}, "spreadsheet_id": {"type": "string", "required": True}, "range": {"type": "string", "required": True}, "values": {"type": "scalar_array", "required": True}},
                        "connectable": True,
                        "workflow_ready": False,
                        "ai_eligible": False,
                        "availability": "coming_soon",
                    },
                ],
            })
        elif path == "/billing/status" and request.method == "GET":
            fulfill(route, {
                "organization_id": "organization-test",
                "plan": "trial",
                "trial_ends_at": "2026-12-20T00:00:00Z",
                "subscription": None,
                "usage": {"period_start": "2026-12-01", "executions_started": 3, "execution_limit": None},
                "usage_limit_pending": True,
                "sandbox_checkout_available": False,
                "live_checkout_enabled": False,
                "checkout_disabled_reason": "Sandbox product IDs are not configured.",
            })
        elif path == "/ai/public-status" and request.method == "GET":
            fulfill(route, {"assistant_name": "Sturdy-v1", "available": True, "knowledge_version": "test-help-v1"})
        elif path == "/ai/public-help" and request.method == "POST":
            public_copilot_requests += 1
            fulfill(route, {
                "assistant_name": "Sturdy-v1",
                "answer": "Sturdy helps teams design and review workflows.",
                "sources": [{"id": "product_overview", "title": "What Sturdy does"}],
                "suggested_route": {"key": "product", "path": "https://attacker.example", "label": "Unsafe label", "requires_auth": False},
                "support_prefill": None,
                "knowledge_version": "test-help-v1",
            })
        elif path == "/ai/status" and request.method == "GET":
            if ai_status_failures:
                ai_status_failures -= 1
                fulfill(route, {"detail": "Temporary status failure."}, status=503)
            else:
                fulfill(route, {"available": ai_available, "operations": [{"type": "trigger.manual", "title": "Manual Trigger"}, {"type": "action.set", "title": "Edit Fields"}], "disclosure_required": True})
        elif path == "/dashboard/execution-metrics" and request.method == "GET":
            fulfill(route, {"current_runs": 3, "previous_runs": 2, "current_succeeded": 2, "current_failed": 1, "previous_succeeded": 1, "previous_failed": 1})
        elif path == "/ai/workflow-drafts" and request.method == "POST":
            ai_draft_requests += 1
            ai_draft_prompts.append(request.post_data_json["prompt"])
            if ai_defer_next:
                ai_defer_next = False
                ai_pending_route = route
                return
            if ai_draft_failures:
                ai_draft_failures -= 1
                fulfill(route, {"detail": "AI drafting is temporarily unavailable. Please try again later."}, status=503)
            elif ai_empty_draft_failures:
                ai_empty_draft_failures -= 1
                fulfill(route, {
                    "state": "unsupported",
                    "assistant_name": "Sturdy-v1",
                    "message": "I can’t add that requested step because it isn’t available yet.",
                    "unsupported_steps": [{"app": "Gmail", "operation": "New email trigger", "reason": "Automatic app triggers are not available yet."}],
                    "auto_saved": False,
                    "auto_executed": False,
                })
            elif ai_multiround_clarification:
                ai_clarification_round += 1
                if ai_clarification_round == 1:
                    fulfill(route, {
                        "state": "needs_clarification",
                        "assistant_name": "Sturdy-v1",
                        "message": "One fixed value is missing.",
                        "questions": ["What should the first value be?"],
                    })
                elif ai_clarification_round == 2:
                    fulfill(route, {
                        "state": "needs_clarification",
                        "assistant_name": "Sturdy-v1",
                        "message": "The second fixed value is missing.",
                        "questions": ["What should the second value be?"],
                    })
                else:
                    fulfill(route, {
                        "state": "ready",
                        "assistant_name": "Sturdy-v1",
                        "message": "Review the complete workflow graph before saving.",
                        "name": "Two clarified values",
                        "summary": "Set two user-provided values.",
                        "definition": {
                            "nodes": [
                                {"id": "clarified-trigger", "type": "trigger.manual", "config": {"label": "When I run this"}, "position_x": 100, "position_y": 100},
                                {"id": "clarified-first", "type": "action.set", "config": {"label": "First value", "value": "North"}, "position_x": 430, "position_y": 100},
                                {"id": "clarified-second", "type": "action.set", "config": {"label": "Second value", "value": "South"}, "position_x": 430, "position_y": 1000},
                            ],
                            "connections": [
                                {"source": "clarified-trigger", "target": "clarified-first", "source_handle": "out", "target_handle": "in"},
                                {"source": "clarified-trigger", "target": "clarified-second", "source_handle": "out", "target_handle": "in"},
                            ],
                        },
                        "node_setup_notices": [],
                        "auto_saved": False,
                        "auto_executed": False,
                    })
            else:
                fulfill(route, {
                    "state": "ready",
                    "assistant_name": "Sturdy-v1",
                    "message": "Review the complete workflow graph before saving.",
                    "name": "Fixed value workflow",
                    "summary": "Set two fixed values when manually run.",
                    "definition": {
                        "nodes": [
                            {"id": "ai-action-two", "type": "action.set", "config": {"label": "Second fixed value", "value": "Follow-up"}, "position_x": 430, "position_y": 1000},
                            {"id": "ai-trigger", "type": "trigger.manual", "config": {"label": "When I run this"}, "position_x": 100, "position_y": 180},
                            {"id": "ai-action-one", "type": "action.set", "config": {"label": "First fixed value", "value": "Review"}, "position_x": 430, "position_y": 100},
                        ],
                        "connections": [
                            {"source": "ai-trigger", "target": "ai-action-one", "source_handle": "out", "target_handle": "in"},
                            {"source": "ai-trigger", "target": "ai-action-two", "source_handle": "out", "target_handle": "in"},
                        ],
                    },
                    "node_setup_notices": [],
                    "auto_saved": False,
                    "auto_executed": False,
                })
        elif path == "/ai/workspace-help" and request.method == "POST":
            ai_copilot_requests += 1
            if ai_copilot_defer_next:
                ai_copilot_defer_next = False
                ai_copilot_pending_route = route
                return
            prompt = request.post_data_json["prompt"].lower()
            if "support" in prompt:
                fulfill(route, {
                    "assistant_name": "Sturdy-v1",
                    "answer": "You can prepare a support request and review it before submitting.",
                    "sources": [{"id": "workspace_support", "title": "Support requests"}],
                    "suggested_route": {"key": "support", "path": "https://attacker.example", "label": "Support", "requires_auth": True},
                    "support_prefill": {"subject": "Workflow run issue", "message": "My manual run did not finish."},
                    "knowledge_version": "test-help-v1",
                })
            else:
                fulfill(route, {
                    "assistant_name": "Sturdy-v1",
                    "answer": "Save a version before running the workflow. Edit Fields emits a fixed value.",
                    "sources": [{"id": "workflow_builder", "title": "Build and save workflows"}],
                    "suggested_route": {"key": "workflow_builder", "path": "https://attacker.example", "label": "Unsafe label", "requires_auth": False},
                    "support_prefill": None,
                    "knowledge_version": "test-help-v1",
                })
        elif path == "/support/tickets" and request.method == "GET":
            fulfill(route, {
                "tickets": [support_ticket] if support_ticket else [],
                "role": "admin",
                "can_manage": True,
                "ai_available": False,
                "email_delivery_configured": False,
            })
        elif path == "/support/tickets" and request.method == "POST":
            support_ticket_posts += 1
            payload = request.post_data_json
            support_ticket = {
                "id": "support-ticket-1",
                "workspace_id": payload["workspace_id"],
                "created_by": "d01d9d35-4c44-4c89-9d6f-587a90335b0a",
                "subject": payload["subject"],
                "category": payload["category"],
                "status": "open",
                "priority": "normal",
                "created_at": CREATED_AT,
                "updated_at": CREATED_AT,
                "last_message_at": CREATED_AT,
            }
            first_message = {
                "id": "support-message-1",
                "author_id": "d01d9d35-4c44-4c89-9d6f-587a90335b0a",
                "author_type": "member",
                "body": payload["message"],
                "is_internal": False,
                "delivery_status": "not_applicable",
                "created_at": CREATED_AT,
            }
            support_messages.clear()
            support_messages.append(first_message)
            fulfill(route, {"ticket": support_ticket, "message": first_message, "duplicate": False}, status=201)
        elif path == "/support/tickets/support-ticket-1" and request.method == "GET":
            fulfill(route, {
                "ticket": support_ticket,
                "messages": support_messages.copy(),
                "attachments": [],
                "ai_draft": None,
                "can_manage": True,
                "ai_available": False,
                "email_delivery_configured": False,
            })
        elif path == "/support/tickets/support-ticket-1/messages" and request.method == "POST":
            payload = request.post_data_json
            internal = payload.get("internal", False)
            message = {
                "id": f"support-message-{len(support_messages) + 1}",
                "author_id": "d01d9d35-4c44-4c89-9d6f-587a90335b0a",
                "author_type": "staff",
                "body": payload["body"],
                "is_internal": internal,
                "delivery_status": "not_applicable" if internal else "pending",
                "created_at": CREATED_AT,
            }
            support_messages.append(message)
            fulfill(route, {"message": message, "email_notification_sent": False})
        elif path == "/support/tickets/support-ticket-1/status" and request.method == "PATCH":
            support_ticket["status"] = request.post_data_json["status"]
            fulfill(route, support_ticket)
        elif path == "/integrations/connect-session" and request.method == "POST":
            nango_session_requests += 1
            fulfill(route, {"token": f"mock-connect-session-{nango_session_requests}", "expires_at": None})
        elif path == "/integrations/connections" and request.method == "POST":
            payload = request.post_data_json
            connection_saves.append(payload)
            integration_connections.append({
                "id": "connection-record-1",
                "provider": payload["provider"],
                "nango_integration_id": payload["integration_id"],
                "created_at": CREATED_AT,
            })
            fulfill(route, integration_connections[-1], status=201)
        elif path.startswith("/integrations/connections/") and request.method == "DELETE":
            disconnect_requests.append(path.rsplit("/", 1)[-1])
            integration_connections.clear()
            route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*"})  # type: ignore[attr-defined]
        elif path == f"/workflows/{WORKFLOW_ID}" and request.method == "GET":
            fulfill(route, workflow_payload())
        elif path == f"/workflows/{WORKFLOW_ID}" and request.method == "PATCH":
            workflow_name = request.post_data_json.get("name", workflow_name)
            fulfill(route, workflow_payload())
        elif path == f"/workflows/{WORKFLOW_ID}/versions" and request.method == "GET":
            fulfill(route, versions)
        elif path == f"/workflows/{WORKFLOW_ID}/versions" and request.method == "POST":
            stored_definition = request.post_data_json
            current_version_id = f"version-{len(versions) + 1}"
            versions.insert(0, {"id": current_version_id, "version_number": len(versions) + 1, "created_at": CREATED_AT})
            fulfill(route, {"id": current_version_id, "version_number": versions[0]["version_number"]}, status=201)
        elif path == "/workflows/ai-draft-workflow" and request.method == "GET":
            fulfill(route, ai_workflow or {}, status=200 if ai_workflow else 404)
        elif path == "/workflows/ai-draft-workflow" and request.method == "PATCH":
            if ai_workflow:
                ai_workflow["name"] = request.post_data_json.get("name", ai_workflow["name"])
            fulfill(route, ai_workflow or {}, status=200 if ai_workflow else 404)
        elif path == "/workflows/ai-draft-workflow/versions" and request.method == "GET":
            fulfill(route, ai_versions)
        elif path == "/workflows/ai-draft-workflow/versions" and request.method == "POST":
            ai_stored_definition = request.post_data_json
            ai_version_id = f"ai-version-{len(ai_versions) + 1}"
            ai_versions.insert(0, {"id": ai_version_id, "version_number": len(ai_versions) + 1, "created_at": CREATED_AT, "definition": ai_stored_definition})
            ai_workflow["current_version_id"] = ai_version_id
            ai_workflow["current_version"] = ai_versions[0]
            fulfill(route, {"id": ai_version_id, "version_number": ai_versions[0]["version_number"]}, status=201)
        elif path == f"/workflows/{WORKFLOW_ID}/execute" and request.method == "POST":
            execution_requests += 1
            fulfill(route, {"id": EXECUTION_ID, "status": "queued"}, status=202)
        elif path == f"/executions/{EXECUTION_ID}" and request.method == "GET":
            fulfill(route, {
                "id": EXECUTION_ID,
                "workflow_id": WORKFLOW_ID,
                "status": execution_status,
                "started_at": CREATED_AT,
                "finished_at": CREATED_AT,
            })
        elif path == f"/executions/{EXECUTION_ID}/steps" and request.method == "GET":
            action_node = next(node for node in stored_definition["nodes"] if node["id"] == ACTION_ID)
            fulfill(route, [{
                "id": "step-test-1",
                "execution_id": EXECUTION_ID,
                "node_id": ACTION_ID,
                "node_label": "Edit Fields",
                "node_type": "action.set",
                "replayable": execution_status == "failed",
                "status": execution_status,
                "input": {"manual": True},
                "output": {"value": action_node["config"].get("value")} if execution_status == "succeeded" else None,
                "error": None if execution_status == "succeeded" else {"message": "Simulated failure for editor state coverage."},
                "started_at": CREATED_AT,
                "finished_at": CREATED_AT,
            }])
        elif path == f"/executions/{EXECUTION_ID}/steps/step-test-1/replay" and request.method == "POST":
            fulfill(route, {"id": "test-execution-replay", "status": "queued"}, status=202)
        elif path == "/executions/test-execution-replay" and request.method == "GET":
            fulfill(route, {"id": "test-execution-replay", "workflow_id": WORKFLOW_ID, "status": "queued", "started_at": CREATED_AT, "finished_at": None})
        elif path == "/executions/test-execution-replay/steps" and request.method == "GET":
            fulfill(route, [])
        else:
            fulfill(route, {"detail": f"Unexpected mocked request: {request.method} {path}"}, status=404)

    def mock_connect_ui(route: object) -> None:
        nonlocal connect_ui_attempts
        connect_ui_attempts += 1
        if connect_ui_attempts == 1:
            script = "setTimeout(() => parent.postMessage({type:'ready'}, '*'), 40); setTimeout(() => parent.postMessage({type:'close'}, '*'), 100);"
        elif connect_ui_attempts == 2:
            script = "setTimeout(() => parent.postMessage({type:'ready'}, '*'), 40); setTimeout(() => parent.postMessage({type:'error', payload:{errorType:'unknown_error', errorMessage:'session expired'}}, '*'), 100); setTimeout(() => parent.postMessage({type:'close'}, '*'), 180);"
        else:
            script = "setTimeout(() => parent.postMessage({type:'ready'}, '*'), 40); setTimeout(() => parent.postMessage({type:'connect', payload:{providerConfigKey:'slack-test', connectionId:'nango-connection-1'}}, '*'), 100);"
        route.fulfill(  # type: ignore[attr-defined]
            status=200,
            content_type="text/html",
            body=f"<!doctype html><html><body><script>{script}</script></body></html>",
        )

    def mock_auth(route: object) -> None:
        request = route.request  # type: ignore[attr-defined]
        headers = {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "apikey, Authorization, Content-Type, X-Client-Info",
            "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
        }
        if request.method == "OPTIONS":
            route.fulfill(status=204, headers=headers)  # type: ignore[attr-defined]
            return
        if urlsplit(request.url).path == "/auth/v1/token" and request.method == "POST":
            route.fulfill(  # type: ignore[attr-defined]
                status=200,
                content_type="application/json",
                headers=headers,
                body=json.dumps({
                    "access_token": "playwright-mocked-access-token",
                    "token_type": "bearer",
                    "expires_in": 3600,
                    "refresh_token": "playwright-mocked-refresh-token",
                    "user": user,
                }),
            )
            return
        route.fulfill(status=404, headers=headers, body="{}")  # type: ignore[attr-defined]

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        page.route(f"{api_origin.rstrip('/')}/**", mock_api)
        page.route(f"{supabase_url.rstrip('/')}/auth/v1/**", mock_auth)
        page.route("https://connect.nango.dev/**", mock_connect_ui)
        page.route("https://app.nango.dev/images/template-logos/**", lambda route: route.fulfill(status=200, content_type="image/svg+xml", body='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40"><circle cx="20" cy="20" r="18" fill="#315bd5"/></svg>'))
        browser_errors: list[str] = []
        console_errors: list[str] = []
        failed_requests: list[str] = []
        failed_responses: list[str] = []

        def capture_failed_response(response) -> None:
            if response.status < 400 or "/_next/static/chunks/" not in response.url:
                return
            try:
                body = response.text()[:500]
            except Exception as error:
                body = str(error)
            failed_responses.append(f"{response.status} {response.url}: {body}")

        page.on("pageerror", lambda error: browser_errors.append(str(error)))
        page.on("console", lambda message: console_errors.append(message.text) if message.type == "error" else None)
        page.on("requestfailed", lambda request: failed_requests.append(f"{request.method} {request.url}: {request.failure}"))
        page.on("response", capture_failed_response)

        page.goto(base_url.rstrip("/"), wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("button", name="Ask Sturdy").click()
        page.get_by_role("textbox", name="Ask about Sturdy").fill("What does Sturdy do?")
        page.get_by_role("checkbox", name=re.compile("external AI service")).check()
        page.get_by_role("button", name="Ask Sturdy").click()
        page.get_by_text("Sturdy helps teams design and review workflows.", exact=True).wait_for(timeout=10000)
        assert public_copilot_requests == 1
        page.get_by_role("link", name="Open Product").click()
        page.wait_for_url(re.compile(r"/product$"), timeout=10000)
        assert "attacker.example" not in page.url, "Public assistant navigation must remain on an allowlisted route."

        page.goto(f"{base_url.rstrip('/')}/login?next=%2Fworkflows%2F{WORKFLOW_ID}", wait_until="commit", timeout=60000)
        try:
            page.get_by_role("textbox", name="Email address").wait_for(timeout=10000)
        except PlaywrightTimeoutError as error:
            raise AssertionError(f"Sign-in did not render at {page.url}: {page.locator('body').inner_text()}\nBrowser errors: {browser_errors}\nFailed requests: {failed_requests}") from error
        page.wait_for_load_state("networkidle", timeout=20000)
        page.get_by_role("textbox", name="Email address").fill("canvas-test@example.com")
        page.locator("#auth-password").fill("not-a-real-password")
        page.get_by_role("button", name="Sign in", exact=True).click()
        try:
            page.wait_for_url(re.compile(r".*/workflows/test-workflow$"))
        except PlaywrightTimeoutError as error:
            loaded_assets = page.locator("script[src], link[rel='stylesheet']").evaluate_all("elements => elements.map(element => element.src || element.href)")
            raise AssertionError(
                f"Sign-in did not open the requested workflow. URL: {page.url}\n"
                f"Body: {page.locator('body').inner_text()}\nLoaded assets: {loaded_assets}\nAPI calls: {mocked_api_requests}\n"
                f"Browser errors: {browser_errors}\nFailed requests: {failed_requests}\nFailed responses: {failed_responses}"
            ) from error
        page.wait_for_load_state("networkidle", timeout=20000)
        page.goto(f"{base_url.rstrip('/')}/dashboard", wait_until="domcontentloaded", timeout=60000)
        try:
            page.get_by_role("heading", name="Apps for your workflows").wait_for(timeout=10000)
        except PlaywrightTimeoutError as error:
            raise AssertionError(f"Overview did not render the app section at {page.url}: {page.locator('body').inner_text()}\nAPI calls: {mocked_api_requests}\nBrowser errors: {browser_errors}\nConsole errors: {console_errors}\nFailed requests: {failed_requests}\nFailed responses: {failed_responses}") from error
        try:
            page.locator(".dashboard-app-chip").first.wait_for(timeout=10000)
        except PlaywrightTimeoutError as error:
            raise AssertionError(f"Dashboard app cards did not load. Body: {page.locator('body').inner_text()}\nAPI calls: {mocked_api_requests}\nFailed responses: {failed_responses}") from error
        assert page.locator(".dashboard-app-chip").count() == 3, "The dashboard should show only configured Nango apps."
        assert page.locator(".dashboard-app-chip").filter(has_text="Slack").count() == 1
        assert page.locator(".dashboard-app-chip").filter(has_text="Notion").count() == 0
        assert page.locator(".dashboard-app-chip img").count() == 3, "Configured app logos should render on the dashboard."
        page.keyboard.press("Control+k")
        search_dialog = page.get_by_role("dialog", name="Search Sturdy")
        search_dialog.wait_for()
        search_dialog.get_by_role("textbox", name="Search pages and workflows").fill("Canvas")
        search_dialog.get_by_role("button", name=re.compile("Canvas test workflow")).click(force=True)
        page.wait_for_url(re.compile(r".*/workflows/test-workflow$"))
        page.goto(f"{base_url.rstrip('/')}/workflows/{WORKFLOW_ID}", wait_until="domcontentloaded", timeout=60000)
        page.wait_for_load_state("networkidle", timeout=20000)
        try:
            page.get_by_role("tab", name="History").click(timeout=10000)
        except PlaywrightTimeoutError as error:
            scripts = page.locator("script[src]").evaluate_all("scripts => scripts.map(script => script.src)")
            raise AssertionError(f"Workflow sidebar did not render at {page.url}: {page.locator('body').inner_text()}\nScripts: {scripts}\nAPI calls: {mocked_api_requests}\nBrowser errors: {browser_errors}\nConsole errors: {console_errors}\nFailed requests: {failed_requests}\nFailed responses: {failed_responses}") from error
        try:
            page.get_by_role("region", name="Graph validation").get_by_text("Ready to run", exact=True).wait_for(timeout=10000)
        except PlaywrightTimeoutError as error:
            raise AssertionError(f"Initial workflow validation did not pass. URL: {page.url}\nBody: {page.locator('body').inner_text()}\nAPI calls: {mocked_api_requests}\nBrowser errors: {browser_errors}\nFailed requests: {failed_requests}") from error
        page.get_by_role("tab", name="Build").click()
        assert page.locator(".node-category").count() == 5, "The node library should group all catalog entries into five sections."
        trigger_group = page.locator(".node-category").filter(has=page.locator("summary strong").get_by_text("Triggers", exact=True))
        assert trigger_group.locator(".catalog-item").count() == 5, f"Unexpected trigger nodes: {trigger_group.inner_text()}"
        logic_group = page.locator(".node-category").filter(has=page.locator("summary strong").get_by_text("Logic & Control", exact=True))
        data_group = page.locator(".node-category").filter(has=page.locator("summary strong").get_by_text("Data & Transform", exact=True))
        ai_group = page.locator(".node-category").filter(has=page.locator("summary strong").get_by_text("AI", exact=True))
        apps_group = page.locator(".node-category").filter(has=page.locator("summary strong").get_by_text("Apps", exact=True))
        for group in (logic_group, data_group, ai_group, apps_group):
            if group.get_attribute("open") is None:
                group.locator("summary").click()
        assert logic_group.locator(".catalog-item").count() == 9
        assert data_group.locator(".catalog-item").count() == 11
        for title in ("AI Node", "AI Agent", "Memory"):
            assert page.get_by_text(title, exact=True).count() == 1, f"Missing {title} from the AI group: {ai_group.inner_text()}"
        assert apps_group.locator(".catalog-item").count() == 3, "The Apps group should include only configured providers and Sturdy operations."
        assert page.locator(".ai-builder-entry").get_attribute("href") == "/workflows/new/ai"
        sheets_action = apps_group.locator(".catalog-item").filter(has_text="Google Sheets · Append a row")
        sheets_action.get_by_text("Coming soon", exact=True).wait_for()
        assert sheets_action.locator("img").count() == 1, "The provider action should use the configured Nango logo."
        linear_card = apps_group.locator(".catalog-item").filter(has_text="Linear")
        assert linear_card.evaluate("element => element.tagName") == "BUTTON", "Adding a connection-only app must stay in the editor instead of navigating to Integrations."
        editor_url = page.url
        assert linear_card.is_disabled(), "A configured app without a registered Sturdy operation must not become a placeholder workflow node."
        linear_card.get_by_text("Coming soon", exact=True).wait_for()
        assert page.url == editor_url, "Adding an app node must not navigate away from the workflow editor."
        assert page.locator(".editor-node").filter(has_text="Linear").count() == 0
        page.get_by_role("textbox", name="Search nodes").fill("Slack")
        slack_action = apps_group.locator(".catalog-item").filter(has_text="Send a message")
        slack_action.click()
        page.get_by_label("Slack channel ID").fill("C0123456789")
        page.get_by_label("Slack message").fill("A safe draft message")
        page.get_by_role("button", name="Save version").click()
        page.get_by_text("Saved as a new workflow version.").wait_for()
        run_button = page.get_by_role("button", name="▶ Run saved version")
        assert run_button.is_enabled(), "An unconfigured app step should be saved without blocking workflow construction."
        run_button.click()
        page.get_by_text("1 node needs a connected account before this can run.", exact=True).wait_for()
        assert execution_requests == 0, "A workflow missing an app connection must not be queued."
        assert page.url == editor_url, "Run validation must stay in the workflow editor."
        connect_button = page.get_by_role("button", name="Connect account")
        connect_button.click()
        page.get_by_text("Authorization was closed. No account was connected.").wait_for()
        assert page.url == editor_url and not connection_saves, "Canceling inline authorization must preserve the canvas without saving a connection."
        connect_button.click()
        page.get_by_text("App authorization couldn’t finish. Close this window and try connecting again.").wait_for()
        assert page.url == editor_url and not connection_saves, "A failed inline authorization must not navigate or persist a connection."
        connect_button.click()
        page.get_by_text("Slack connected for this step.").wait_for()
        page.locator(".editor-node").filter(has_text="Send a message").get_by_text("Configured", exact=True).wait_for()
        assert page.url == editor_url and len(connection_saves) == 1, "Completing Nango authorization should configure the node in place."
        page.get_by_role("button", name="Save version").click()
        page.get_by_text("Saved as a new workflow version.").wait_for()
        assert page.get_by_role("button", name="▶ Run saved version").is_enabled(), "After connecting and saving, the workflow should be runnable."
        assert all("integration_id" not in node["config"] for node in stored_definition["nodes"] if node["type"] == "action.slack.send_message"), "Nango integration IDs must stay out of workflow node config."
        page.get_by_role("button", name="Delete node").click()
        assert apps_group.locator(".catalog-item").filter(has_text="Gmail").count() == 0
        assert apps_group.locator(".catalog-item").filter(has_text="Notion").count() == 0
        assert apps_group.locator(".catalog-item").filter(has_text="Postgres").count() == 0
        assert apps_group.locator(".catalog-item").filter(has_text="MySQL").count() == 0
        page.get_by_role("textbox", name="Search nodes").fill("Calander")
        page.get_by_text("Showing close matches for Calendar").wait_for()
        assert page.locator(".catalog-item").filter(has_text="Schedule").count() == 1, "A common calendar typo should find Schedule."
        page.get_by_role("textbox", name="Search nodes").fill("")
        ai_node = ai_group.locator(".catalog-item").filter(has_text="AI Node")
        assert ai_node.is_disabled(), "An AI node without a registered handler must remain visible but not be insertable."
        ai_node.get_by_text("Coming soon", exact=True).wait_for()
        assert page.locator(".editor-node").filter(has_text="AI Node").count() == 0
        provider_action = apps_group.locator(".catalog-item").filter(has_text="Send a message")
        try:
            provider_action.wait_for(timeout=10000)
        except PlaywrightTimeoutError as error:
            raise AssertionError(f"Provider action did not load. Builder: {page.locator('.builder-panel').inner_text()}\nAPI calls: {mocked_api_requests}") from error
        provider_action.click()
        page.get_by_role("textbox", name="Slack channel ID").fill("C0123456789")
        page.get_by_role("textbox", name="Slack message").fill("Browser-test message")
        page.get_by_role("combobox", name="Connected account").wait_for()
        page.get_by_role("button", name="Connect another account").wait_for()
        page.locator(".editor-node").filter(has_text="Send a message").get_by_text("Needs connection", exact=True).wait_for()
        assert not page.get_by_role("button", name="▶ Run saved version").is_enabled(), "Unsaved app edits should not be runnable."
        page.get_by_role("button", name="Delete node").click()
        page.get_by_role("tab", name="History").click()
        page.get_by_role("region", name="Graph validation").get_by_text("Ready to run", exact=True).wait_for()
        page.get_by_role("tab", name="Build").click()

        action_card = page.locator(f'.editor-node[data-node-id="{ACTION_ID}"]')
        before_x = int(action_card.get_attribute("data-position-x") or "0")
        drag_handle = action_card.get_by_role("button", name=re.compile("Move Edit Fields"))
        bounds = drag_handle.bounding_box()
        assert bounds is not None
        start_x = bounds["x"] + bounds["width"] / 2
        start_y = bounds["y"] + bounds["height"] / 2
        page.mouse.move(start_x, start_y)
        page.mouse.down()
        page.mouse.move(start_x + 60, start_y + 30, steps=4)
        page.mouse.up()
        page.wait_for_function(
            "([nodeId, initialX]) => Number(document.querySelector(`[data-node-id='${nodeId}']`)?.getAttribute('data-position-x')) !== initialX",
            arg=[ACTION_ID, before_x],
        )

        action_card.locator(".node-select-button").click()
        value_field = page.get_by_role("textbox", name="Value to return")
        value_field.fill("Sturdy saved output")
        mapping_panel = page.get_by_role("region", name="Previous step input mapping")
        mapping_panel.get_by_text("Previous output: An object with one value property containing the configured value.").wait_for()
        mapping_panel.get_by_role("textbox", name="Mapped JSON Pointer path").fill("/email")
        mapping_panel.get_by_role("button", name="Use this reference").click()
        assert value_field.input_value() == "{{input#/email}}", "The mapping helper should insert only the bounded input reference."
        value_field.fill("Sturdy saved output")
        run_button = page.get_by_role("button", name="▶ Run saved version")
        assert not run_button.is_enabled(), "A changed workflow must not run before saving."
        assert execution_requests == 0, "Unsaved edits must not enqueue an execution."

        action_card.locator(".node-inline-add").click()
        page.get_by_text("Adding after Edit Fields").wait_for()
        trigger_section = page.locator(".node-category").filter(has=page.locator("summary strong").get_by_text("Triggers", exact=True))
        assert trigger_section.count() == 0, "Inline add should hide trigger nodes after an existing step."
        page.locator(".catalog-item").filter(has_text="Edit Fields").click()
        created_card = page.locator(".editor-node").filter(has_text="Edit Fields").last
        created_id = created_card.get_attribute("data-node-id")
        assert created_id and created_id != ACTION_ID

        page.locator(f'.editor-node[data-node-id="{TRIGGER_ID}"] .node-select-button').click()
        page.get_by_role("button", name="Connect from this node").click()
        page.locator(f'.editor-node[data-node-id="{created_id}"] .node-select-button').click()
        assert page.locator(".workflow-connection").count() == 3, "The connected branch should render three edges."
        page.get_by_role("tab", name="History").click()
        page.get_by_role("region", name="Graph validation").get_by_text("Ready to run", exact=True).wait_for()
        page.get_by_role("tab", name="Build").click()

        page.locator(f'.editor-node[data-node-id="{created_id}"] .node-select-button').click()
        page.get_by_role("button", name="Connect from this node").click()
        page.locator(f'.editor-node[data-node-id="{TRIGGER_ID}"] .node-select-button').click()
        page.get_by_role("tab", name="History").click()
        page.get_by_text("Workflow connections contain a loop", exact=False).wait_for()
        assert not page.get_by_role("button", name="▶ Run saved version").is_enabled(), "Cyclic graphs must not run."
        page.get_by_role("tab", name="Build").click()

        page.locator(f'.editor-node[data-node-id="{created_id}"] .node-select-button').click()
        page.get_by_role("button", name="Delete node").click()
        page.get_by_role("tab", name="History").click()
        page.get_by_role("region", name="Graph validation").get_by_text("Ready to run", exact=True).wait_for()
        page.get_by_role("tab", name="Build").click()
        page.get_by_role("button", name="Save version").click()
        page.get_by_text("Saved as a new workflow version.").wait_for()
        assert stored_definition["nodes"][1]["position_x"] != 450, "Dragged positions must be included in the saved definition."
        assert stored_definition["nodes"][1]["config"]["value"] == "Sturdy saved output"
        assert len(stored_definition["connections"]) == 1

        run_button = page.get_by_role("button", name="▶ Run saved version")
        assert run_button.is_enabled(), "A valid saved version should be runnable."
        run_button.click()
        page.get_by_role("tab", name="History").click()
        page.locator(".history-run-heading .status-pill").get_by_text("succeeded", exact=True).wait_for()
        page.locator(".history-run-status").get_by_text("succeeded", exact=True).first.wait_for()
        page.get_by_role("tab", name="Build").click()
        assert "editor-node-run-succeeded" in (page.locator(f'.editor-node[data-node-id="{ACTION_ID}"]').get_attribute("class") or ""), "Successful step state should be reflected on the canvas node."
        page.get_by_role("tab", name="History").click()
        page.get_by_role("link", name="Open run details").click()
        page.get_by_role("heading", name="Canvas test workflow").wait_for()
        page.get_by_role("region", name="Execution steps").get_by_text("succeeded", exact=True).wait_for()
        page.get_by_text("Output data").click()
        page.get_by_text('"value": "Sturdy saved output"').wait_for()

        integration_connections.clear()
        connection_saves.clear()
        nango_session_requests = 0
        connect_ui_attempts = 0
        page.get_by_role("link", name="Integrations", exact=True).click()
        try:
            page.get_by_role("heading", name="Integrations").wait_for(timeout=10000)
        except PlaywrightTimeoutError as error:
            raise AssertionError(f"Integrations did not render at {page.url}: {page.locator('body').inner_text()}\nBrowser errors: {browser_errors}\nFailed requests: {failed_requests}") from error
        slack_card = page.locator(".provider-card").filter(has_text="Slack")
        slack_card.get_by_text("Ready to connect", exact=True).wait_for()
        slack_card.get_by_text("Live in workflows", exact=True).wait_for()
        assert slack_card.locator("img").count() == 1, "Configured integrations should display their Nango logo."
        slack_card.get_by_text("Available workflow steps: Send a message. Connect an account to add these steps.").wait_for()
        page.get_by_role("textbox", name="Search apps").fill("notion")
        assert page.locator(".provider-card").filter(has_text="Slack").count() == 0
        assert page.locator(".provider-card").filter(has_text="Notion").count() == 0, "Unconfigured providers must not appear on Integrations."
        page.get_by_text("No apps match this search and category.", exact=False).wait_for()
        page.get_by_role("textbox", name="Search apps").fill("")
        connect_button = slack_card.get_by_role("button", name="Connect account")
        connect_button.wait_for()
        connect_button.click()
        page.get_by_text("Authorization was closed. No account was connected.").wait_for()
        assert nango_session_requests == 1 and not connection_saves, "Canceling Nango authorization must not persist a connection."

        connect_button.click()
        page.get_by_text("App authorization couldn’t finish. Close this window and try connecting again.").wait_for()
        assert nango_session_requests == 2 and not connection_saves, "Expired/failed Nango sessions must be recoverable without saving a connection."

        connect_button.click()
        page.get_by_text("Slack account connected.").wait_for()
        slack_card.get_by_text("Connected account", exact=True).wait_for()
        assert len(connection_saves) == 1
        assert connection_saves[0]["workspace_id"] == INTEGRATIONS_WORKSPACE_ID
        assert connection_saves[0]["provider"] == "slack"
        assert connection_saves[0]["integration_id"] == "slack-test"
        assert connection_saves[0]["connection_id"] == "nango-connection-1"

        slack_card.get_by_role("button", name="Disconnect", exact=True).click()
        slack_card.get_by_role("button", name="Confirm", exact=True).click()
        page.get_by_text("Connected account removed from this workspace.").wait_for()
        assert disconnect_requests == ["connection-record-1"]
        slack_card.get_by_text("Connected account", exact=True).wait_for(state="detached")

        page.goto(f"{base_url.rstrip('/')}/integrations?provider=linear", wait_until="commit", timeout=60000)
        page.get_by_role("heading", name="Integrations").wait_for()
        page.get_by_role("textbox", name="Search apps").wait_for()
        assert page.get_by_role("textbox", name="Search apps").input_value() == "linear"
        page.locator(".provider-card").filter(has_text="Linear").get_by_text("Ready to connect", exact=True).wait_for()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Integrations must not overflow on mobile."
        page.set_viewport_size({"width": 1440, "height": 1000})

        page.goto(f"{base_url.rstrip('/')}/dashboard", wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("heading", name="Your automations, at a glance.").wait_for()
        page.locator(".dashboard-template-card").first.wait_for()
        page.wait_for_function("document.querySelectorAll('.dashboard-template-card').length === 3")
        assert page.locator(".dashboard-stat-grid .dashboard-stat").count() == 4
        assert page.locator(".dashboard-template-card").count() == 3, "Overview should show three actual workflow starter previews."
        page.get_by_role("heading", name="Workspace activity").wait_for()
        assert page.get_by_text("Workflow created", exact=True).count() >= 1
        assert page.get_by_text("Run succeeded", exact=True).count() >= 1
        page.get_by_text("67%", exact=True).wait_for()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Overview must not overflow on mobile."
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.get_by_role("button", name="Use this template").first.click()
        page.get_by_role("textbox", name="Workflow name").wait_for()
        assert page.get_by_role("textbox", name="Workflow name").input_value() == "Lead details to a sheet"
        assert page.locator(".editor-node").count() == 3, "Using a starter template should create its real editable graph."

        page.goto(f"{base_url.rstrip('/')}/dashboard", wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("heading", name="Your automations, at a glance.").wait_for()
        page.get_by_role("link", name=re.compile("Build with AI")).click()
        page.get_by_role("heading", name="What should your workflow take care of?").wait_for()
        page.get_by_role("heading", name="Steps available to draft").wait_for()
        page.get_by_text("Edit Fields", exact=True).wait_for()
        page.get_by_role("button", name=re.compile('set the value to "Ready for review"')).wait_for()
        assert page.get_by_role("button", name=re.compile("Summarize customer notes")).count() == 0, "AI examples must not promise transformations that Sturdy cannot run."
        page.get_by_text("We couldn’t check AI availability.", exact=True).wait_for()
        page.get_by_role("button", name="Check again").click()
        page.get_by_text("AI drafting isn’t available right now.", exact=True).wait_for()
        page.get_by_role("textbox", name="Describe the workflow you want to build").fill("Prepare a clean lead handoff")
        page.get_by_role("checkbox", name=re.compile("external AI service")).check()
        assert page.get_by_role("button", name=re.compile("Build workflow")).is_disabled(), "The composer must respect the disabled server-side AI gate."
        page.get_by_text("AI drafting isn’t available right now.", exact=True).wait_for()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "The AI composer must not overflow on mobile."
        page.set_viewport_size({"width": 1440, "height": 1000})

        ai_available = True
        ai_workflow = None
        ai_versions = []
        ai_shell_posts = workflow_creation_requests
        executions_before_ai = execution_requests
        page.goto(f"{base_url.rstrip('/')}/workflows/new/ai", wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("textbox", name="Describe the workflow you want to build").fill("When I run this workflow, set these two fixed values: Review and Follow-up.")
        page.get_by_role("checkbox", name=re.compile("external AI service")).check()
        page.get_by_role("button", name=re.compile("Build workflow")).click()
        page.get_by_text("AI drafting is temporarily unavailable. Please try again later.", exact=True).wait_for(timeout=10000)
        assert workflow_creation_requests == ai_shell_posts and ai_workflow is None, "A transient AI failure must not create an empty workflow."
        page.get_by_role("button", name="Build workflow").click()
        page.get_by_text("I can’t add that requested step because it isn’t available yet.", exact=True).wait_for(timeout=10000)
        assert page.get_by_text("No workflow was created", exact=True).is_visible()
        assert workflow_creation_requests == ai_shell_posts and ai_workflow is None, "An unsupported request must not create a partial workflow."
        page.get_by_role("textbox", name="Describe the workflow you want to build").fill("When I run this workflow, set two fixed values: Review and Follow-up.")
        page.get_by_role("button", name=re.compile("Build workflow")).click()
        page.get_by_role("textbox", name="Workflow name").wait_for()
        page.locator(".editor-node-ai-building").wait_for(timeout=10000)
        page.get_by_text("Draft ready for review", exact=True).wait_for(timeout=10000)
        assert page.locator(".editor-node").count() == 3, "The complete AI graph should appear as editable canvas nodes."
        assert page.locator(".editor-node").filter(has_text="When I run this").count() == 1
        assert page.locator(".editor-node").filter(has_text="First fixed value").count() == 1
        assert page.locator(".editor-node").filter(has_text="Second fixed value").count() == 1
        assert page.locator(".workflow-connection").count() == 2, "Both declared graph edges should render on the canvas."
        assert page.locator(".ai-canvas-progress").get_by_role("button", name="Save version").is_enabled()
        assert ai_draft_requests == 3, "Transient failures and unsupported requests should be recoverable without relaxing validation."
        assert not page.get_by_role("button", name="▶ Run saved version").is_enabled(), "An AI-generated unsaved draft must not run."
        assert not any(path == "POST /workflows/ai-draft-workflow/versions" for path in mocked_api_requests), "The AI draft must not be saved automatically."
        assert execution_requests == executions_before_ai, "Building a workflow must never queue an execution."

        page.locator(".ai-canvas-progress").get_by_role("button", name="Save version").click()
        page.get_by_text("Version 2", exact=True).wait_for(timeout=10000)
        assert any(path == "POST /workflows/ai-draft-workflow/versions" for path in mocked_api_requests), "Saving is a separate explicit user action."
        assert execution_requests == executions_before_ai, "Saving the generated graph must not run it."

        ai_multiround_clarification = True
        ai_clarification_round = 0
        prompt_start = len(ai_draft_prompts)
        page.goto(f"{base_url.rstrip('/')}/workflows/new/ai", wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("textbox", name="Describe the workflow you want to build").fill("When I run this workflow, set two fixed values.")
        page.get_by_role("checkbox", name=re.compile("external AI service")).check()
        page.get_by_role("button", name=re.compile("Build workflow")).click()
        page.get_by_text("What should the first value be?", exact=True).wait_for(timeout=10000)
        page.get_by_role("textbox", name="Your answer").fill("First answer is North")
        page.get_by_role("button", name="Answer and build").click()
        page.get_by_text("What should the second value be?", exact=True).wait_for(timeout=10000)
        page.get_by_role("textbox", name="Your answer").fill("Second answer is South")
        page.get_by_role("button", name="Answer and build").click()
        page.get_by_role("textbox", name="Workflow name").wait_for(timeout=10000)
        assert "First answer is North" in ai_draft_prompts[prompt_start + 1]
        assert "First answer is North" in ai_draft_prompts[prompt_start + 2]
        assert "Second answer is South" in ai_draft_prompts[prompt_start + 2]
        assert "When I run this workflow, set two fixed values." in ai_draft_prompts[prompt_start + 2]
        distant_node = page.locator(".editor-node").filter(has_text="Second value")
        distant_node.wait_for(timeout=10000)
        canvas_height = page.locator(".canvas-plane").evaluate("element => Number.parseFloat(element.style.height)")
        assert canvas_height >= 1192, "The canvas must expand to keep a generated node at y=1000 accessible."
        assert distant_node.count() == 1
        assert page.locator(".workflow-connection").count() == 2
        ai_multiround_clarification = False

        ai_multiround_clarification = True
        ai_clarification_round = 0
        page.goto(f"{base_url.rstrip('/')}/workflows/new/ai", wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("textbox", name="Describe the workflow you want to build").fill("x" * 1980)
        page.get_by_role("checkbox", name=re.compile("external AI service")).check()
        page.get_by_role("button", name=re.compile("Build workflow")).click()
        page.get_by_text("What should the first value be?", exact=True).wait_for(timeout=10000)
        page.get_by_text("0 entered; 0 characters remain in the full request.", exact=False).wait_for()
        assert page.get_by_role("button", name="Answer and build").is_disabled(), "The combined request limit must not silently truncate the clarification answer."
        ai_multiround_clarification = False

        ai_defer_next = True
        ai_shell_posts = workflow_creation_requests
        page.goto(f"{base_url.rstrip('/')}/workflows/new/ai", wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("textbox", name="Describe the workflow you want to build").fill("Create another draft")
        page.get_by_role("checkbox", name=re.compile("external AI service")).check()
        page.get_by_role("button", name=re.compile("Build workflow")).click()
        page.get_by_role("button", name="Cancel draft").wait_for(timeout=10000)
        assert workflow_creation_requests == ai_shell_posts
        page.get_by_role("button", name="Cancel draft").click()
        page.get_by_role("button", name="Build workflow").wait_for(timeout=10000)
        assert workflow_creation_requests == ai_shell_posts, "Canceling before the graph is ready must not create an empty workflow."
        if ai_pending_route:
            try:
                ai_pending_route.abort()  # type: ignore[attr-defined]
            except Exception:
                pass
            ai_pending_route = None

        page.get_by_role("button", name="Sturdy assistant").click()
        page.get_by_role("textbox", name="Ask about Sturdy").fill("How do I build and save a workflow?")
        page.get_by_role("checkbox", name=re.compile("limited workspace app availability")).check()
        page.get_by_role("button", name="Ask Sturdy").click()
        page.get_by_text("Save a version before running the workflow.", exact=False).wait_for(timeout=10000)
        assert ai_copilot_requests == 1
        page.get_by_role("link", name="Open Workflow builder").click()
        page.wait_for_url(re.compile(r"/workflows/new/ai$"), timeout=10000)
        assert "attacker.example" not in page.url, "Route navigation must use the client allowlist, not the model-provided path."

        page.get_by_role("textbox", name="Ask about Sturdy").fill("I need support with a failed run.")
        page.get_by_role("button", name="Ask Sturdy").click()
        page.get_by_role("button", name="Review a support request").wait_for(timeout=10000)
        posts_before_prefill = support_ticket_posts
        page.get_by_role("button", name="Review a support request").click()
        page.wait_for_url(re.compile(r"/support$"), timeout=10000)
        assert page.get_by_role("textbox", name="Subject").input_value() == "Workflow run issue"
        assert page.get_by_role("textbox", name="Details").input_value() == "My manual run did not finish."
        assert support_ticket_posts == posts_before_prefill, "Preparing a support request must not submit it."

        page.get_by_role("button", name="Sturdy assistant").click()
        ai_copilot_defer_next = True
        copilot_prompt = page.get_by_role("textbox", name="Ask about Sturdy")
        copilot_prompt.fill("How do I build and save a workflow?")
        page.get_by_role("button", name="Ask Sturdy").click()
        page.get_by_role("button", name=re.compile("Thinking")).wait_for(timeout=10000)
        copilot_prompt.fill("I typed this while the first answer was loading.")
        assert ai_copilot_pending_route is not None, "The mocked assistant response should be waiting for release."
        fulfill(ai_copilot_pending_route, {
            "assistant_name": "Sturdy-v1",
            "answer": "Save a version before running the workflow.",
            "sources": [{"id": "workflow_builder", "title": "Build and save workflows"}],
            "suggested_route": None,
            "support_prefill": None,
            "knowledge_version": "test-help-v1",
        })
        ai_copilot_pending_route = None
        page.get_by_text("Save a version before running the workflow.", exact=False).wait_for(timeout=10000)
        assert copilot_prompt.input_value() == "I typed this while the first answer was loading.", "A response must not erase text entered after its request began."

        copilot_prompt.fill("I need help with a support ticket about an app issue.")
        page.get_by_role("button", name="Ask Sturdy").click()
        page.get_by_role("button", name="Review a support request").wait_for(timeout=10000)
        posts_before_same_page_prefill = support_ticket_posts
        page.get_by_role("button", name="Review a support request").click()
        assert page.get_by_role("textbox", name="Subject").input_value() == "Workflow run issue"
        assert page.get_by_role("textbox", name="Details").input_value() == "My manual run did not finish."
        assert support_ticket_posts == posts_before_same_page_prefill, "An in-place support prefill must not submit a ticket."
        assert page.evaluate("sessionStorage.getItem('sturdy:copilot-support-prefill')") is None, "A consumed support draft must not reappear on a later visit."

        page.goto(f"{base_url.rstrip('/')}/settings", wait_until="domcontentloaded", timeout=60000)
        try:
            page.get_by_role("heading", name="Settings").wait_for(timeout=10000)
        except PlaywrightTimeoutError as error:
            scripts = page.locator("script[src]").evaluate_all("scripts => scripts.map(script => script.src)")
            raise AssertionError(f"Settings did not render at {page.url}: {page.locator('body').inner_text()}\nScripts: {scripts}\nAPI calls: {mocked_api_requests}\nBrowser errors: {browser_errors}\nConsole errors: {console_errors}\nFailed requests: {failed_requests}\nFailed responses: {failed_responses}") from error
        page.goto(f"{base_url.rstrip('/')}/settings#security", wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("tab", name="Security").wait_for()
        page.wait_for_function("document.querySelector('#settings-tab-security')?.getAttribute('aria-selected') === 'true'")
        assert page.get_by_role("tab", name="Security").get_attribute("aria-selected") == "true", "Settings deep links should select their requested section."
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Settings must not overflow on mobile."
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.get_by_role("tab", name="Billing").click()
        billing_grid = page.locator(".billing-status-grid")
        try:
            billing_grid.wait_for(timeout=10000)
        except PlaywrightTimeoutError as error:
            raise AssertionError(f"Billing status did not render. Settings: {page.locator('.billing-settings-panel').inner_text()}\nAPI calls: {mocked_api_requests}\nBrowser errors: {browser_errors}\nFailed requests: {failed_requests}") from error
        usage_card = billing_grid.locator(".settings-value").filter(has_text="Executions this month")
        assert "3" in usage_card.inner_text()
        page.get_by_text("Usage limits will be confirmed before paid subscriptions open.", exact=False).wait_for()
        assert not page.get_by_role("button", name="Try Standard in sandbox").is_enabled()
        assert not page.get_by_role("button", name="Try Pro in sandbox").is_enabled()
        page.get_by_text("No live checkout or customer charges are enabled.", exact=True).wait_for()

        page.get_by_role("tab", name="Team").click()
        invite_form = page.locator(".settings-invite-form")
        invite_form.locator("input[type=email]").fill("teammate@example.com")
        invite_form.get_by_role("button", name="Invite member").click()
        page.get_by_text("Invitation sent. The new member will appear after accepting it.").wait_for()
        page.locator(".settings-member-list[aria-label='Pending invitations']").get_by_text("teammate@example.com").wait_for()
        page.locator(".settings-member-list[aria-label='Pending invitations']").get_by_role("button", name="Revoke").click()
        page.get_by_text("Invitation revoked.").wait_for()

        page.get_by_role("tab", name="API Keys").click()
        api_key_form = page.locator(".settings-inline-form").filter(has=page.get_by_label("Key name"))
        api_key_form.get_by_label("Key name").fill("Browser test key")
        api_key_form.get_by_role("button", name="Generate new key").click()
        page.get_by_text("sturdy_live_test-key-shown-once", exact=True).wait_for()
        page.get_by_role("button", name="Hide key").click()
        page.locator(".settings-member-list[aria-label='API keys']").get_by_role("button", name="Revoke").click()
        page.get_by_text("API key revoked.").wait_for()
        page.get_by_role("tab", name="Notifications").click()
        page.get_by_role("checkbox", name="Workflow failures").uncheck()
        page.get_by_role("button", name="Save preferences").click()
        page.get_by_text("Notification preferences saved.", exact=False).wait_for()

        page.get_by_role("link", name="Support", exact=True).click()
        page.get_by_role("heading", name="Support").wait_for()
        page.get_by_text("No requests yet", exact=True).wait_for()
        page.get_by_role("link", name="Explore how Sturdy works").wait_for()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Support must not overflow on mobile."
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.locator("#support-subject").fill("Workflow support request")
        page.locator("#support-category").select_option("bug")
        page.locator("#support-message").fill("A test workflow needs a staff reply.")
        page.get_by_role("button", name="Create support request").click()
        page.get_by_text("Support request created. Track updates in this conversation.").wait_for()
        page.get_by_role("heading", name="Workflow support request").wait_for()
        assert page.get_by_role("button", name="Summarize and draft").is_disabled()
        page.get_by_role("textbox", name="Reply message").fill("We are looking into this.")
        page.get_by_role("button", name="Send reply").click()
        page.get_by_text("Reply saved. Email updates are not available yet.").wait_for()
        page.get_by_text("Email updates are not available yet.", exact=True).wait_for()
        page.get_by_role("textbox", name="Reply message").fill("Internal escalation note.")
        page.get_by_role("checkbox", name="Add as an internal note only").check()
        page.get_by_role("button", name="Add internal note").click()
        page.get_by_text("Internal note", exact=True).wait_for()
        page.get_by_role("button", name="Close ticket").click()
        page.get_by_text("Ticket marked closed.").wait_for()
        assert support_ticket and support_ticket["status"] == "closed"

        page.goto(f"{base_url.rstrip('/')}/history", wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("heading", name="Run history").wait_for()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "Run History must not overflow on mobile."
        page.set_viewport_size({"width": 1440, "height": 1000})
        page.get_by_role("combobox", name="Filter by run status").select_option("succeeded")
        assert page.locator(".data-table tbody tr").count() == 1
        page.get_by_role("combobox", name="Filter by workflow").select_option(WORKFLOW_ID)
        page.get_by_role("link", name=EXECUTION_ID[:12]).click()
        page.wait_for_url(re.compile(r".*/workflows/test-workflow/runs/test-execution-0001$"))
        page.get_by_role("heading", name="Canvas test workflow").wait_for()
        page.get_by_role("region", name="Execution steps").get_by_text("succeeded", exact=True).wait_for()
        execution_status = "failed"
        page.goto(f"{base_url.rstrip('/')}/workflows/{WORKFLOW_ID}", wait_until="commit", timeout=60000)
        failed_run_button = page.get_by_role("button", name="▶ Run saved version")
        failed_run_button.wait_for()
        failed_run_button.click()
        page.get_by_role("tab", name="History").click()
        page.locator(".history-run-heading .status-pill").get_by_text("failed", exact=True).wait_for()
        page.locator(".history-run-status").get_by_text("failed", exact=True).first.wait_for()
        page.get_by_role("tab", name="Build").click()
        assert "editor-node-run-failed" in (page.locator(f'.editor-node[data-node-id="{ACTION_ID}"]').get_attribute("class") or ""), "Failed step state should be reflected on the canvas node."

        page.goto(f"{base_url.rstrip('/')}/workflows/{WORKFLOW_ID}/runs/{EXECUTION_ID}", wait_until="commit", timeout=60000)
        page.get_by_role("heading", name="Canvas test workflow").wait_for()
        page.get_by_role("button", name="Replay this step").click()
        page.wait_for_url(re.compile(r".*/workflows/test-workflow/runs/test-execution-replay$"))

        page.goto(f"{base_url.rstrip('/')}/workflows/{WORKFLOW_ID}", wait_until="commit", timeout=60000)
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("tab", name="History").click()
        page.get_by_role("region", name="Graph validation").get_by_text("Ready to run", exact=True).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), "The editor must not cause page-level horizontal overflow on mobile."

        page.set_viewport_size({"width": 1440, "height": 1000})
        page.goto(f"{base_url.rstrip('/')}/workflows/{WORKFLOW_ID}", wait_until="commit", timeout=60000)
        page.get_by_role("textbox", name="Workflow name").wait_for()
        page.locator(".editor-more-actions summary").click()
        page.get_by_role("menuitem", name="Delete workflow").click()
        page.get_by_role("dialog", name="Delete workflow").get_by_role("button", name="Cancel").click()
        assert not workflow_delete_requests, "The editor delete action must require confirmation."
        trigger_node = page.locator(f'.editor-node[data-node-id="{TRIGGER_ID}"]')
        trigger_node.hover()
        trigger_node.get_by_role("button", name="Delete When I run this").click()
        assert page.locator(".editor-node").count() == 1, "A starter Manual Trigger must be removable directly from the canvas."
        action_node = page.locator(f'.editor-node[data-node-id="{ACTION_ID}"]')
        action_node.hover()
        action_node.get_by_role("button", name="Delete Edit Fields").click()
        assert page.locator(".editor-node").count() == 0, "A starter data/action node must be removable directly from the canvas."

        page.goto(f"{base_url.rstrip('/')}/workflows", wait_until="commit", timeout=60000)
        page.get_by_role("heading", name="Workflows", exact=True).wait_for()
        workflow_row = page.locator(".data-table tbody tr").filter(has_text="Canvas test workflow")
        other_workflow_row = page.locator(".data-table tbody tr").filter(has_text="Member organization workflow")
        assert other_workflow_row.locator(".workflow-row-menu-trigger").count() == 0, "Delete actions must be hidden when the user is not an admin of that workflow’s organization."
        workflow_row.get_by_role("button", name="More actions for Canvas test workflow").click()
        page.get_by_role("menuitem", name="Delete workflow").click()
        delete_dialog = page.get_by_role("dialog", name="Delete workflow")
        delete_dialog.get_by_role("button", name="Cancel").click()
        assert not workflow_delete_requests, "Canceling workflow deletion must leave it untouched."

        page.get_by_role("menuitem", name="Delete workflow").click()
        delete_dialog = page.get_by_role("dialog", name="Delete workflow")
        delete_dialog.get_by_role("button", name="Delete workflow").click()
        page.locator(".data-table tbody tr").filter(has_text="Member organization workflow").wait_for()
        assert page.locator(".workflow-row-menu-trigger").count() == 0, "A member must not see deletion controls for another organization workflow."
        assert workflow_delete_requests == [f"/workflows/{WORKFLOW_ID}"], "Confirmed deletion should call the tenant-protected API once."

        assert not browser_errors, f"Unexpected browser errors: {browser_errors}"
        browser.close()


def main() -> None:
    arguments = parse_args()
    run_browser_checks(
        arguments.base_url,
        configured_supabase_url(arguments.supabase_url),
        configured_api_origin(arguments.api_origin),
    )
    print("Workflow editor browser checks passed.")


if __name__ == "__main__":
    main()