import json
import ipaddress
import math
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

MAX_INPUT_BYTES = 4 * 1024 * 1024
MAX_OUTPUT_BYTES = 4 * 1024 * 1024
MAX_PROVIDER_RESPONSE_BYTES = 1024 * 1024

PROVIDER_OPERATIONS = {
    "action.google_sheets.append_row": {
        "provider": "google-sheet",
        "operation": "append_row",
        "title": "Append row",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "spreadsheet_id", "range", "values"],
        "ai_config_fields": ["values"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "spreadsheet_id": {"type": "string", "required": True, "max_length": 200},
            "range": {"type": "string", "required": True, "max_length": 200},
            "values": {"type": "scalar_array", "required": True, "max_items": 100},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.google_sheets.read_rows": {
        "provider": "google-sheet",
        "operation": "read_rows",
        "http_method": "GET",
        "title": "Read rows",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "spreadsheet_id", "range"],
        "ai_config_fields": ["spreadsheet_id", "range", "value_render_option"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "spreadsheet_id": {"type": "string", "required": True, "max_length": 200},
            "range": {"type": "string", "required": True, "max_length": 200},
            "value_render_option": {"type": "string", "required": False, "enum": ["FORMATTED_VALUE", "UNFORMATTED_VALUE", "FORMULA"]},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.slack.send_message": {
        "provider": "slack",
        "operation": "send_message",
        "title": "Send message",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "channel", "text"],
        "ai_config_fields": ["text"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "channel": {"type": "string", "required": True, "max_length": 80},
            "text": {"type": "string", "required": True, "max_length": 10000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.gmail.send_email": {
        "provider": "google-mail",
        "operation": "send_email",
        "title": "Send email",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "to", "subject", "body"],
        "ai_config_fields": ["to", "subject", "body"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "to": {"type": "string", "required": True, "max_length": 320},
            "subject": {"type": "string", "required": True, "max_length": 998},
            "body": {"type": "string", "required": True, "max_length": 20000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.google_calendar.create_event": {
        "provider": "google-calendar",
        "operation": "create_event",
        "title": "Create event",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "calendar_id", "summary", "start", "end"],
        "ai_config_fields": ["summary", "start", "end", "description"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "calendar_id": {"type": "string", "required": True, "max_length": 320},
            "summary": {"type": "string", "required": True, "max_length": 1024},
            "start": {"type": "string", "required": True, "max_length": 40},
            "end": {"type": "string", "required": True, "max_length": 40},
            "description": {"type": "string", "required": False, "max_length": 8000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.notion.create_page": {
        "provider": "notion",
        "operation": "create_page",
        "fixed_headers": {"Notion-Version": "2022-06-28"},
        "title": "Create page",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "parent_page_id", "title"],
        "ai_config_fields": ["parent_page_id", "title", "content"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "parent_page_id": {"type": "uuid", "required": True},
            "title": {"type": "string", "required": True, "max_length": 2000},
            "content": {"type": "string", "required": False, "max_length": 2000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.airtable.create_record": {
        "provider": "airtable",
        "operation": "create_record",
        "title": "Create record",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "base_id", "table", "fields_json"],
        "ai_config_fields": ["base_id", "table", "fields_json"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "base_id": {"type": "string", "required": True, "max_length": 43},
            "table": {"type": "string", "required": True, "max_length": 200},
            "fields_json": {"type": "string", "required": True, "max_length": 20000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.telegram.send_message": {
        "provider": "telegram",
        "operation": "send_message",
        "title": "Send message",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "chat_id", "text"],
        "ai_config_fields": ["chat_id", "text"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "chat_id": {"type": "string", "required": True, "max_length": 100},
            "text": {"type": "string", "required": True, "max_length": 4096},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.discord.send_message": {
        "provider": "discord",
        "operation": "send_message",
        "title": "Send channel message",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "channel_id", "content"],
        "ai_config_fields": ["channel_id", "content"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "channel_id": {"type": "string", "required": True, "max_length": 20},
            "content": {"type": "string", "required": True, "max_length": 2000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.stripe.create_customer": {
        "provider": "stripe",
        "operation": "create_customer",
        "body_format": "form",
        "title": "Create customer",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "email"],
        "ai_config_fields": ["email", "name", "description"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "email": {"type": "string", "required": True, "max_length": 320},
            "name": {"type": "string", "required": False, "max_length": 250},
            "description": {"type": "string", "required": False, "max_length": 350},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.stripe.create_payment_link": {
        "provider": "stripe",
        "operation": "create_payment_link",
        "body_format": "form",
        "title": "Create payment link",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "price_id", "quantity"],
        "ai_config_fields": ["price_id", "quantity"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "price_id": {"type": "string", "required": True, "max_length": 100},
            "quantity": {"type": "integer", "required": True, "minimum": 1, "maximum": 100},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.supabase.insert_row": {
        "provider": "supabase",
        "operation": "insert_row",
        "fixed_headers": {"Prefer": "return=representation"},
        "title": "Insert row",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "table", "values_json"],
        "ai_config_fields": ["table", "values_json"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "table": {"type": "string", "required": True, "max_length": 63},
            "values_json": {"type": "string", "required": True, "max_length": 20000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.supabase.read_rows": {
        "provider": "supabase",
        "operation": "read_rows",
        "http_method": "GET",
        "title": "Read rows",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["connection_record_id", "table", "select_columns", "limit"],
        "ai_config_fields": ["table", "select_columns", "limit", "filter_column", "filter_operator", "filter_value"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "connection_record_id": {"type": "uuid", "required": True},
            "table": {"type": "string", "required": True, "max_length": 63},
            "select_columns": {"type": "string", "required": True, "max_length": 500},
            "limit": {"type": "integer", "required": True, "minimum": 1, "maximum": 500},
            "filter_column": {"type": "string", "required": False, "max_length": 63},
            "filter_operator": {"type": "string", "required": False, "max_length": 8},
            "filter_value": {"type": "string", "required": False, "max_length": 200},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
}
DATA_OPERATIONS = {
    "logic.filter": "Filter items",
    "data.sort": "Sort items",
    "data.limit": "Limit items",
    "data.rename_fields": "Rename a field",
}
AI_NODE_TYPES = {"ai.model"}
AI_NODE_PROVIDERS = {"openai", "anthropic", "openrouter", "mistral", "deepseek", "glm"}
HTTP_NODE_TYPES = {"action.http"}
HTTP_SECRET_FIELD_PATTERN = re.compile(r"(?:auth|api[_-]?key|token|secret|password|credential|cookie)", re.IGNORECASE)
DATA_OPERATION_FIELDS = {
    "logic.filter": {"field", "operator", "value"},
    "data.sort": {"field", "direction"},
    "data.limit": {"limit"},
    "data.rename_fields": {"source_field", "target_field"},
}
FILTER_OPERATORS = {"equals", "not_equals", "contains", "exists", "not_exists"}
REPLAYABLE_NODE_TYPES = {"action.set", *PROVIDER_OPERATIONS, *DATA_OPERATIONS, *AI_NODE_TYPES, *HTTP_NODE_TYPES}
WORKFLOW_NODE_TYPES = {"trigger.manual", *REPLAYABLE_NODE_TYPES}
DATA_MAPPING_FIELDS = {
    "action.set": {"value"},
    "ai.model": {"prompt"},
    "action.http": {"query_params_json", "body_json"},
    "logic.filter": {"value"},
    "action.google_sheets.append_row": {"values"},
    "action.slack.send_message": {"text"},
    "action.gmail.send_email": {"to", "subject", "body"},
    "action.google_calendar.create_event": {"summary", "start", "end", "description"},
    "action.notion.create_page": {"title", "content"},
    "action.airtable.create_record": {"fields_json"},
    "action.telegram.send_message": {"text"},
    "action.discord.send_message": {"content"},
    "action.stripe.create_customer": {"email", "name", "description"},
    "action.stripe.create_payment_link": {"quantity"},
    "action.supabase.insert_row": {"values_json"},
    "action.supabase.read_rows": {"filter_value"},
}
JSON_TEXT_CONFIG_FIELDS = {
    "action.http": {"query_params_json", "body_json"},
    "action.airtable.create_record": {"fields_json"},
    "action.supabase.insert_row": {"values_json"},
}
NODE_OUTPUT_DESCRIPTIONS = {
    "trigger.manual": "The JSON payload supplied when the workflow starts; its shape is user-defined.",
    "action.set": "An object with one value property containing the configured value.",
    "logic.filter": "An array containing only matching input records; each record's fields are preserved.",
    "data.sort": "The input array in the selected order; each record's fields are preserved.",
    "data.limit": "The input array limited to the configured number of items.",
    "data.rename_fields": "The input object or array of objects with the selected field renamed; other fields are preserved.",
    "ai.model": "An object with text (the completion), provider, and model properties.",
    "action.http": "An object with status_code, content_type, and body; body is parsed JSON, plain text, or null.",
    "action.supabase.read_rows": "An object with rows (an array of row objects) and count properties.",
}
INPUT_MAPPING_PATTERN = re.compile(r"\{\{input#(?P<pointer>[^{}]{0,256})\}\}")
INPUT_MAPPING_INTENT_PATTERN = re.compile(r"(?:\{\{\s*(?:input|nodes?|steps?)\b|\$\{|\$ref\b)", re.IGNORECASE)
JSON_POINTER_PATTERN = re.compile(r"^(?:/(?:[^~/{}]|~[01])*)*$")
MAX_INPUT_MAPPING_POINTER_LENGTH = 256
MAX_INPUT_MAPPING_DEPTH = 16
MAX_INPUT_MAPPINGS_PER_NODE = 100

CORE_OPERATIONS = {
    "trigger.manual": {
        "provider": None,
        "operation": "manual",
        "title": "Manual Trigger",
        "input_ports": [],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": [],
        "ai_config_fields": [],
        "config_schema": {"label": {"type": "string", "required": False, "max_length": 120}},
        "allow_multiple_inputs": False,
        "entrypoint": True,
    },
    "action.set": {
        "provider": None,
        "operation": "set_value",
        "title": "Edit Fields",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": [],
        "ai_config_fields": ["value"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "value": {"type": "json", "required": False},
        },
        "allow_multiple_inputs": True,
        "join_semantics": "wait_for_all_parent_outputs",
        "entrypoint": False,
    },
    "ai.model": {
        "provider": None,
        "operation": "generate_completion",
        "title": "AI completion",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 0, "max_connections": 1, "required": False}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["prompt"],
        "ai_config_fields": ["prompt"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "provider": {"type": "string", "required": False, "max_length": 32},
            "model": {"type": "string", "required": False, "max_length": 200},
            "prompt": {"type": "string", "required": True, "max_length": 10000},
            "max_tokens": {"type": "integer", "required": False, "minimum": 1, "maximum": 8192},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.http": {
        "provider": None,
        "operation": "http_request",
        "title": "HTTP Request",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 0, "max_connections": 1, "required": False}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["host", "method", "path"],
        "ai_config_fields": ["host", "method", "path", "query_params_json", "body_json", "use_input_as_body", "accept"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "host": {"type": "string", "required": True, "max_length": 253},
            "method": {"type": "string", "required": True, "enum": ["GET", "POST"]},
            "path": {"type": "string", "required": True, "max_length": 2048},
            "query_params_json": {"type": "string", "required": False, "max_length": 8000},
            "body_json": {"type": "string", "required": False, "max_length": 20000},
            "use_input_as_body": {"type": "boolean", "required": False},
            "accept": {"type": "string", "required": False, "enum": ["application/json", "text/plain"]},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "action.http": {
        "provider": None,
        "operation": "http_request",
        "title": "HTTP Request",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 0, "max_connections": 1, "required": False}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["host", "method", "path"],
        "ai_config_fields": ["host", "method", "path", "query_params_json", "body_json", "use_input_as_body", "accept"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "host": {"type": "string", "required": True, "max_length": 253},
            "method": {"type": "string", "required": True, "enum": ["GET", "POST"]},
            "path": {"type": "string", "required": True, "max_length": 2048},
            "query_params_json": {"type": "string", "required": False, "max_length": 8000},
            "body_json": {"type": "string", "required": False, "max_length": 20000},
            "use_input_as_body": {"type": "boolean", "required": False},
            "accept": {"type": "string", "required": False, "enum": ["application/json", "text/plain"]},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "logic.filter": {
        "provider": None,
        "operation": "filter",
        "title": "Filter items",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["field", "operator"],
        "ai_config_fields": ["field", "operator", "value"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "field": {"type": "string", "required": True, "max_length": 120},
            "operator": {"type": "string", "required": True, "enum": sorted(FILTER_OPERATORS)},
            "value": {"type": "string", "required": False, "max_length": 2000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "data.sort": {
        "provider": None,
        "operation": "sort",
        "title": "Sort items",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["field", "direction"],
        "ai_config_fields": ["field", "direction"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "field": {"type": "string", "required": True, "max_length": 120},
            "direction": {"type": "string", "required": True, "enum": ["asc", "desc"]},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "data.limit": {
        "provider": None,
        "operation": "limit",
        "title": "Limit items",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["limit"],
        "ai_config_fields": ["limit"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "limit": {"type": "integer", "required": True, "minimum": 0, "maximum": 1000},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
    "data.rename_fields": {
        "provider": None,
        "operation": "rename_field",
        "title": "Rename a field",
        "input_ports": [{"name": "in", "data_type": "json", "min_connections": 1, "max_connections": 1, "required": True}],
        "output_ports": [{"name": "out", "data_type": "json", "max_connections": None}],
        "required_output_ports": [],
        "required_fields": ["source_field", "target_field"],
        "ai_config_fields": ["source_field", "target_field"],
        "config_schema": {
            "label": {"type": "string", "required": False, "max_length": 120},
            "source_field": {"type": "string", "required": True, "max_length": 120},
            "target_field": {"type": "string", "required": True, "max_length": 120},
        },
        "allow_multiple_inputs": False,
        "entrypoint": False,
    },
}

NODE_CONTRACTS = {**CORE_OPERATIONS, **PROVIDER_OPERATIONS}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_provider_config(node_type: str, config: dict[str, Any]) -> dict[str, str]:
    operation = PROVIDER_OPERATIONS.get(node_type)
    if operation is None:
        raise ValueError("Provider operation is not enabled in this execution build.")
    if isinstance(config, dict) and set(config) - set(operation["config_schema"]):
        raise ValueError("Provider operation settings contain unsupported fields.")
    validate_node_config(node_type, config, require_required=True)

    connection_record_id = config.get("connection_record_id")
    try:
        UUID(connection_record_id)
    except (ValueError, TypeError, AttributeError) as error:
        raise ValueError("Select a connected account before running this operation.") from error

    if node_type in {"action.google_sheets.append_row", "action.google_sheets.read_rows"}:
        spreadsheet_id = config.get("spreadsheet_id")
        sheet_range = config.get("range")
        values = config.get("values")
        if not isinstance(spreadsheet_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}", spreadsheet_id):
            raise ValueError("Enter a valid Google spreadsheet ID.")
        if not isinstance(sheet_range, str) or not re.fullmatch(r"[A-Za-z0-9_ !:$'.,-]{1,200}", sheet_range):
            raise ValueError("Enter a valid Google Sheets range, such as Sheet1!A1.")
        if node_type == "action.google_sheets.append_row":
            if not isinstance(values, list) or not values or len(values) > 100:
                raise ValueError("Add between 1 and 100 cell values for the new row.")
            if any(
                not isinstance(value, (str, int, float, bool, type(None)))
                or isinstance(value, float) and not math.isfinite(value)
                or isinstance(value, str) and len(value) > 10000
                for value in values
            ):
                raise ValueError("Google Sheets row values must be short JSON scalar values.")
    elif node_type == "action.slack.send_message":
        channel = config.get("channel")
        text = config.get("text")
        if not isinstance(channel, str) or not re.fullmatch(r"[A-Z0-9]{2,80}", channel):
            raise ValueError("Enter a Slack channel or conversation ID.")
        if not isinstance(text, str) or not text.strip() or len(text) > 10000:
            raise ValueError("Enter a Slack message with 1 to 10,000 characters.")
    elif node_type == "action.gmail.send_email":
        recipient = config.get("to")
        subject = config.get("subject")
        body = config.get("body")
        if not isinstance(recipient, str) or not re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+",
            recipient,
        ):
            raise ValueError("Enter one valid recipient email address.")
        if not isinstance(subject, str) or not subject.strip() or "\r" in subject or "\n" in subject:
            raise ValueError("Enter an email subject without line breaks.")
        if not isinstance(body, str) or not body.strip():
            raise ValueError("Enter an email message body.")
    elif node_type == "action.google_calendar.create_event":
        calendar_id = config.get("calendar_id")
        summary = config.get("summary")
        description = config.get("description", "")
        if not isinstance(calendar_id, str) or calendar_id in {".", ".."} or not re.fullmatch(r"[A-Za-z0-9._%+-]{1,320}", calendar_id):
            raise ValueError("Enter a valid Google Calendar ID or use primary.")
        if not isinstance(summary, str) or not summary.strip():
            raise ValueError("Enter an event title.")
        if not isinstance(description, str):
            raise ValueError("Enter a valid event description.")
        start = _parse_event_datetime(config.get("start"))
        end = _parse_event_datetime(config.get("end"))
        if end <= start:
            raise ValueError("Event end must be after the start.")
    elif node_type == "action.notion.create_page":
        try:
            UUID(str(config.get("parent_page_id", "")))
        except ValueError as error:
            raise ValueError("Enter a valid Notion parent page ID.") from error
        title = config.get("title")
        content = config.get("content", "")
        if not isinstance(title, str) or not title.strip():
            raise ValueError("Enter a Notion page title.")
        if not isinstance(content, str):
            raise ValueError("Enter valid Notion page content.")
    elif node_type == "action.airtable.create_record":
        base_id = config.get("base_id")
        table = config.get("table")
        if not isinstance(base_id, str) or not re.fullmatch(r"app[A-Za-z0-9]{10,40}", base_id):
            raise ValueError("Enter a valid Airtable base ID.")
        if not isinstance(table, str) or not table.strip() or table in {".", ".."} or any(char in table for char in "/\\\r\n\x00"):
            raise ValueError("Enter a valid Airtable table name or ID.")
        try:
            fields = json.loads(str(config.get("fields_json", "")))
        except json.JSONDecodeError as error:
            raise ValueError("Enter Airtable fields as a JSON object.") from error
        if not isinstance(fields, dict) or not fields or len(fields) > 100:
            raise ValueError("Enter between 1 and 100 Airtable fields.")
        if any(
            not isinstance(key, str) or not key.strip() or len(key) > 100
            or not isinstance(value, (str, int, float, bool, type(None)))
            or isinstance(value, float) and not math.isfinite(value)
            or isinstance(value, str) and len(value) > 10000
            for key, value in fields.items()
        ):
            raise ValueError("Airtable fields must have short names and JSON scalar values.")
    elif node_type == "action.telegram.send_message":
        chat_id = config.get("chat_id")
        text = config.get("text")
        if not isinstance(chat_id, str) or not re.fullmatch(r"(?:-?\d{1,20}|@[A-Za-z0-9_]{5,32})", chat_id):
            raise ValueError("Enter a Telegram chat ID or channel username.")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Enter a Telegram message.")
    elif node_type == "action.discord.send_message":
        channel_id = config.get("channel_id")
        content = config.get("content")
        if not isinstance(channel_id, str) or not re.fullmatch(r"\d{17,20}", channel_id):
            raise ValueError("Enter a valid Discord channel ID.")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("Enter a Discord message.")
    elif node_type == "action.stripe.create_customer":
        email = config.get("email")
        if not isinstance(email, str) or not re.fullmatch(
            r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+",
            email,
        ):
            raise ValueError("Enter a valid customer email address.")
    elif node_type == "action.stripe.create_payment_link":
        price_id = config.get("price_id")
        quantity = config.get("quantity")
        if not isinstance(price_id, str) or not re.fullmatch(r"price_[A-Za-z0-9]{6,100}", price_id):
            raise ValueError("Enter a valid Stripe price ID.")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or not 1 <= quantity <= 100:
            raise ValueError("Payment link quantity must be between 1 and 100.")
    elif node_type == "action.supabase.insert_row":
        _validate_supabase_table(config.get("table"))
        fields = _parse_scalar_fields(config.get("values_json"), "Supabase")
        if not fields:
            raise ValueError("Enter at least one Supabase row field.")
    else:
        _validate_supabase_table(config.get("table"))
        columns = config.get("select_columns")
        if not isinstance(columns, str) or not columns.strip():
            raise ValueError("Choose one or more Supabase columns to read.")
        selected_columns = columns.split(",")
        if len(selected_columns) > 20 or any(
            column.strip() != "*" and not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", column.strip())
            for column in selected_columns
        ):
            raise ValueError("Use * or a comma-separated list of up to 20 column names.")
        limit = config.get("limit")
        if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 500:
            raise ValueError("Supabase read limit must be between 1 and 500.")
        filter_values = [config.get(key) for key in ("filter_column", "filter_operator", "filter_value")]
        if any(value not in (None, "") for value in filter_values):
            filter_column, filter_operator, filter_value = filter_values
            if not isinstance(filter_column, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", filter_column):
                raise ValueError("Enter a valid Supabase filter column.")
            if filter_operator not in {"eq", "neq", "gt", "gte", "lt", "lte", "is"}:
                raise ValueError("Choose a supported Supabase filter operator.")
            if not isinstance(filter_value, str) or not re.fullmatch(r"[A-Za-z0-9_@.-]{1,200}", filter_value):
                raise ValueError("Enter a safe Supabase filter value.")
            if filter_operator == "is" and filter_value not in {"true", "false", "null"}:
                raise ValueError("Supabase is filters support only true, false, or null.")
    return operation


def _validate_supabase_table(value: Any) -> None:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", value):
        raise ValueError("Enter a valid Supabase table name.")


def _parse_scalar_fields(value: Any, provider_name: str) -> dict[str, Any]:
    if not isinstance(value, str):
        raise ValueError(f"Enter {provider_name} row fields as a JSON object.")
    try:
        fields = json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError(f"Enter {provider_name} row fields as a JSON object.") from error
    if not isinstance(fields, dict) or len(fields) > 100:
        raise ValueError(f"Enter between 1 and 100 {provider_name} row fields.")
    if any(
        not isinstance(key, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,62}", key)
        or not isinstance(field_value, (str, int, float, bool, type(None)))
        or isinstance(field_value, float) and not math.isfinite(field_value)
        or isinstance(field_value, str) and len(field_value) > 10000
        for key, field_value in fields.items()
    ):
        raise ValueError(f"{provider_name} row fields must use short column names and scalar values.")
    return fields


def _parse_event_datetime(value: Any) -> datetime:
    if not isinstance(value, str):
        raise ValueError("Event start and end must include an explicit time zone.")
    normalized = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as error:
        raise ValueError("Enter event times in ISO 8601 format.") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Event start and end must include an explicit time zone.")
    return parsed


def _find_input_mapping_tokens(value: Any) -> list[str]:
    if isinstance(value, str):
        matches = list(INPUT_MAPPING_PATTERN.finditer(value))
        if any(
            len(match.group("pointer")) > MAX_INPUT_MAPPING_POINTER_LENGTH
            or not JSON_POINTER_PATTERN.fullmatch(match.group("pointer"))
            or len(match.group("pointer").split("/")) - 1 > MAX_INPUT_MAPPING_DEPTH
            for match in matches
        ):
            raise ValueError("A workflow input mapping reference has an invalid JSON Pointer.")
        if INPUT_MAPPING_INTENT_PATTERN.search(INPUT_MAPPING_PATTERN.sub("", value)):
            raise ValueError("Node settings contain an invalid workflow input mapping reference.")
        return [match.group(0) for match in matches]
    if isinstance(value, dict):
        return [token for item in value.values() for token in _find_input_mapping_tokens(item)]
    if isinstance(value, list):
        return [token for item in value for token in _find_input_mapping_tokens(item)]
    return []


def _config_input_mappings(node_type: str, config: Any) -> dict[str, list[str]]:
    if not isinstance(config, dict):
        return {}
    mappings: dict[str, list[str]] = {}
    for field, value in config.items():
        if field in JSON_TEXT_CONFIG_FIELDS.get(node_type, set()) and isinstance(value, str):
            if INPUT_MAPPING_PATTERN.fullmatch(value):
                tokens = _find_input_mapping_tokens(value)
            elif INPUT_MAPPING_INTENT_PATTERN.search(value):
                try:
                    tokens = _find_input_mapping_tokens(json.loads(value))
                except (json.JSONDecodeError, TypeError) as error:
                    raise ValueError("JSON settings with mapped input must be valid JSON.") from error
            else:
                tokens = []
        else:
            tokens = _find_input_mapping_tokens(value)
        if tokens:
            if field not in DATA_MAPPING_FIELDS.get(node_type, set()):
                raise ValueError(f"Node setting '{field}' does not support mapped input.")
            mappings[field] = tokens
    if sum(len(tokens) for tokens in mappings.values()) > MAX_INPUT_MAPPINGS_PER_NODE:
        raise ValueError("A node has too many input mapping references.")
    return mappings


def has_node_input_mappings(node_type: str, config: Any) -> bool:
    return bool(_config_input_mappings(node_type, config))


def is_input_mapping_reference(value: Any) -> bool:
    return isinstance(value, str) and INPUT_MAPPING_PATTERN.fullmatch(value) is not None


def _input_mapping_value(input_data: Any, token: str) -> Any:
    match = INPUT_MAPPING_PATTERN.fullmatch(token)
    if match is None:
        raise ValueError("Node settings contain an invalid workflow input mapping reference.")
    pointer = match.group("pointer")
    current = input_data
    if not pointer:
        return current
    for raw_segment in pointer.split("/")[1:]:
        segment = raw_segment.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict) and segment in current:
            current = current[segment]
        elif isinstance(current, list) and re.fullmatch(r"(?:0|[1-9][0-9]*)", segment) and int(segment) < len(current):
            current = current[int(segment)]
        else:
            raise ValueError("A mapped input field is missing from the previous step output.")
    return current


def _mapping_value_as_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    try:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    except (TypeError, ValueError) as error:
        raise ValueError("A mapped input value is not valid JSON data.") from error


def _resolve_input_mapping_value(value: Any, input_data: Any) -> Any:
    if isinstance(value, str):
        exact_match = INPUT_MAPPING_PATTERN.fullmatch(value)
        if exact_match:
            return _input_mapping_value(input_data, exact_match.group(0))
        return INPUT_MAPPING_PATTERN.sub(
            lambda match: _mapping_value_as_text(_input_mapping_value(input_data, match.group(0))),
            value,
        )
    if isinstance(value, dict):
        return {key: _resolve_input_mapping_value(item, input_data) for key, item in value.items()}
    if isinstance(value, list):
        return [_resolve_input_mapping_value(item, input_data) for item in value]
    return value


def resolve_node_input_mappings(node_type: str, config: dict[str, Any], input_data: Any) -> dict[str, Any]:
    mappings = _config_input_mappings(node_type, config)
    if not mappings:
        return config
    schema = NODE_CONTRACTS[node_type]["config_schema"]
    resolved: dict[str, Any] = {}
    for field, value in config.items():
        if field in JSON_TEXT_CONFIG_FIELDS.get(node_type, set()) and isinstance(value, str):
            if not _find_input_mapping_tokens(value):
                resolved[field] = value
                continue
            if INPUT_MAPPING_PATTERN.fullmatch(value):
                mapped_value = _resolve_input_mapping_value(value, input_data)
            else:
                mapped_value = _resolve_input_mapping_value(json.loads(value), input_data)
            try:
                resolved[field] = json.dumps(mapped_value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
            except (TypeError, ValueError) as error:
                raise ValueError("Mapped JSON settings contain an invalid value.") from error
            continue
        resolved_value = _resolve_input_mapping_value(value, input_data)
        field_schema = schema.get(field, {})
        if field_schema.get("type") == "string" and not isinstance(resolved_value, str):
            resolved_value = _mapping_value_as_text(resolved_value)
        resolved[field] = resolved_value
    return resolved


def validate_node_config(node_type: str, config: Any, *, require_required: bool = False, _skip_http_validation: bool = False) -> None:
    contract = NODE_CONTRACTS.get(node_type)
    if contract is None:
        raise ValueError("Node type is not registered for execution.")
    if not isinstance(config, dict):
        raise ValueError("Node settings must be an object.")

    config_schema = contract["config_schema"]
    mappings = _config_input_mappings(node_type, config)
    unexpected = set(config) - set(config_schema)
    if unexpected:
        raise ValueError("Node settings contain an unsupported configuration field.")
    if require_required:
        missing = set(contract["required_fields"]) - set(config)
        if missing:
            raise ValueError("Node settings are missing required fields.")

    for key, value in config.items():
        field = config_schema[key]
        field_type = field["type"]
        if key in mappings and isinstance(value, str) and INPUT_MAPPING_PATTERN.fullmatch(value):
            continue
        if field_type == "string" and not isinstance(value, str):
            raise ValueError(f"Node setting '{key}' must be text.")
        if field_type == "string" and field.get("enum") and value not in field["enum"]:
            raise ValueError(f"Node setting '{key}' must be one of the supported options.")
        if field_type == "integer":
            if type(value) is not int:
                raise ValueError(f"Node setting '{key}' must be a whole number.")
            if value < field.get("minimum", value) or value > field.get("maximum", value):
                raise ValueError(f"Node setting '{key}' is outside the supported range.")
        if field_type == "uuid":
            if value == "" and not require_required:
                continue
            try:
                UUID(value)
            except (ValueError, TypeError, AttributeError) as error:
                raise ValueError(f"Node setting '{key}' must be a valid reference.") from error
        if field_type == "scalar_array":
            if not isinstance(value, list) or not value or len(value) > field.get("max_items", 100):
                raise ValueError(f"Node setting '{key}' must be a non-empty list of values.")
            if any(
                not isinstance(item, (str, int, float, bool, type(None)))
                or isinstance(item, float) and not math.isfinite(item)
                or isinstance(item, str) and len(item) > 10000
                for item in value
            ):
                raise ValueError(f"Node setting '{key}' contains an invalid value.")
        if field_type == "json":
            try:
                json.dumps(value, allow_nan=False)
            except (TypeError, ValueError) as error:
                raise ValueError(f"Node setting '{key}' must be valid JSON data.") from error
        maximum = field.get("max_length")
        if maximum is not None and isinstance(value, str) and len(value) > maximum:
            raise ValueError(f"Node setting '{key}' is too long.")
    if node_type in DATA_OPERATIONS:
        validate_data_config(node_type, config)
    if node_type in HTTP_NODE_TYPES and not _skip_http_validation:
        validate_http_request_config(config)


def validate_ai_model_config(config: Any, *, require_provider: bool = True) -> dict[str, Any]:
    validate_node_config("ai.model", config, require_required=True)
    provider = config.get("provider")
    model = config.get("model")
    prompt = config.get("prompt")
    max_tokens = config.get("max_tokens", 1024)
    if require_provider and (not isinstance(provider, str) or provider not in AI_NODE_PROVIDERS):
        raise ValueError("Choose one of the supported AI providers.")
    if require_provider and (not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9._:/-]{1,200}", model)):
        raise ValueError("Choose a model from the selected provider.")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("Enter an AI prompt.")
    if type(max_tokens) is not int or not 1 <= max_tokens <= 8192:
        raise ValueError("Choose an output limit between 1 and 8,192 tokens.")
    return {"provider": provider, "model": model, "prompt": prompt.strip(), "max_tokens": max_tokens}


def validate_http_request_config(config: Any, allowed_hosts: list[str] | None = None) -> dict[str, Any]:
    validate_node_config("action.http", config, require_required=True, _skip_http_validation=True)
    if not isinstance(config, dict):
        raise ValueError("HTTP request settings must be an object.")
    host = config.get("host")
    if not isinstance(host, str) or host != host.strip().lower() or len(host) > 253:
        raise ValueError("Enter an exact lowercase hostname from the approved list.")
    if not re.fullmatch(r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", host):
        raise ValueError("Enter a public hostname; URLs, ports, IP addresses, and wildcard hosts are not allowed.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise ValueError("IP address destinations are not allowed.")
    if allowed_hosts is not None and host not in {item.strip().lower().rstrip(".") for item in allowed_hosts}:
        raise ValueError("This hostname is not on the administrator-approved HTTP allowlist.")
    method = config.get("method")
    if method not in {"GET", "POST"}:
        raise ValueError("Only GET and POST are supported for generic HTTP requests.")
    path = config.get("path")
    if (
        not isinstance(path, str)
        or not path.startswith("/")
        or path.startswith("//")
        or any(char in path for char in "?#%\\\r\n\x00")
        or any(part in {".", ".."} for part in path.split("/"))
    ):
        raise ValueError("Use a relative API path without a query string, fragment, escape, or traversal segment.")
    query_params_value = config.get("query_params_json", "")
    query_params = (
        {}
        if isinstance(query_params_value, str) and INPUT_MAPPING_PATTERN.fullmatch(query_params_value)
        else _parse_http_json_object(query_params_value, "query parameters", maximum_items=30)
    )
    for key, value in query_params.items():
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_.\[\]-]{1,100}", key) or HTTP_SECRET_FIELD_PATTERN.search(key):
            raise ValueError("HTTP query parameter names are invalid or include a credential field.")
        if not isinstance(value, (str, int, float, bool, type(None))) or isinstance(value, float) and not math.isfinite(value):
            raise ValueError("HTTP query parameters must use scalar values.")
        if isinstance(value, str) and (len(value) > 1000 or any(char in value for char in "\r\n\x00")):
            raise ValueError("HTTP query parameter values are invalid or too long.")
    use_input_as_body = config.get("use_input_as_body", False)
    if not isinstance(use_input_as_body, bool):
        raise ValueError("Choose whether to use the connected input as the request body.")
    body_json = config.get("body_json", "")
    if not isinstance(body_json, str):
        raise ValueError("HTTP body must be JSON text.")
    if method == "GET" and (use_input_as_body or body_json.strip()):
        raise ValueError("GET requests cannot include a request body.")
    if use_input_as_body and body_json.strip():
        raise ValueError("Choose either connected input or a fixed JSON body, not both.")
    body_is_mapped = bool(INPUT_MAPPING_PATTERN.fullmatch(body_json))
    if body_json.strip() and not body_is_mapped:
        body = _parse_http_json_body(body_json)
        if _contains_http_secret_field(body):
            raise ValueError("Do not include credentials in a generic HTTP request; use a connected integration instead.")
    accept = config.get("accept", "application/json")
    if accept not in {"application/json", "text/plain"}:
        raise ValueError("Choose a supported response format.")
    body = _parse_http_json_body(body_json) if body_json.strip() and not body_is_mapped else None
    return {"host": host, "method": method, "path": path, "query_params": query_params, "body": body, "use_input_as_body": use_input_as_body, "accept": accept}


def _parse_http_json_object(value: Any, label: str, *, maximum_items: int) -> dict[str, Any]:
    if value in (None, ""):
        return {}
    if not isinstance(value, str):
        raise ValueError(f"HTTP {label} must be JSON text.")
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError(f"Enter {label} as valid JSON.") from error
    if not isinstance(parsed, dict) or len(parsed) > maximum_items:
        raise ValueError(f"Enter an HTTP {label} JSON object with at most {maximum_items} fields.")
    return parsed


def _parse_http_json_body(value: str) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError as error:
        raise ValueError("Enter the HTTP body as valid JSON.") from error


def _contains_http_secret_field(value: Any) -> bool:
    if isinstance(value, dict):
        return any(
            isinstance(key, str) and HTTP_SECRET_FIELD_PATTERN.search(key)
            or _contains_http_secret_field(item)
            for key, item in value.items()
        )
    if isinstance(value, list):
        return any(_contains_http_secret_field(item) for item in value)
    return False


def validate_data_config(node_type: str, config: dict[str, Any]) -> dict[str, Any]:
    fields = DATA_OPERATION_FIELDS.get(node_type)
    if fields is None:
        raise ValueError("Data operation is not enabled in this execution build.")
    if not isinstance(config, dict):
        raise ValueError("Data operation settings must be an object.")
    if set(config) - (fields | {"label"}):
        raise ValueError("Data operation settings contain unsupported fields.")
    label = config.get("label")
    if label is not None and (not isinstance(label, str) or len(label) > 120):
        raise ValueError("Data operation step name must be at most 120 characters.")

    validated: dict[str, Any] = {}
    if label is not None:
        validated["label"] = label
    if node_type == "logic.filter":
        field = config.get("field")
        operator = config.get("operator")
        if not isinstance(field, str) or not field.strip() or len(field) > 120:
            raise ValueError("Enter a field name to filter.")
        if not isinstance(operator, str) or operator not in FILTER_OPERATORS:
            raise ValueError("Choose a supported filter operator.")
        validated.update({"field": field.strip(), "operator": operator})
        if operator in {"equals", "not_equals", "contains"}:
            value = config.get("value")
            if not isinstance(value, str) or len(value) > 2000:
                raise ValueError("Filter values must be text no longer than 2,000 characters.")
            validated["value"] = value
        elif "value" in config:
            raise ValueError("This filter operator does not accept a value.")
    elif node_type == "data.sort":
        field = config.get("field")
        direction = config.get("direction", "asc")
        if not isinstance(field, str) or not field.strip() or len(field) > 120:
            raise ValueError("Enter a field name to sort by.")
        if not isinstance(direction, str) or direction not in {"asc", "desc"}:
            raise ValueError("Choose ascending or descending sort order.")
        validated.update({"field": field.strip(), "direction": direction})
    elif node_type == "data.limit":
        limit = config.get("limit")
        if type(limit) is not int or not 0 <= limit <= 1000:
            raise ValueError("The item limit must be a whole number from 0 to 1,000.")
        validated["limit"] = limit
    else:
        source_field = config.get("source_field")
        target_field = config.get("target_field")
        if not isinstance(source_field, str) or not source_field.strip() or len(source_field) > 120:
            raise ValueError("Enter the current field name.")
        if not isinstance(target_field, str) or not target_field.strip() or len(target_field) > 120:
            raise ValueError("Enter the new field name.")
        if source_field.strip() == target_field.strip():
            raise ValueError("The current and new field names must be different.")
        validated.update({"source_field": source_field.strip(), "target_field": target_field.strip()})
    return validated


def _is_finite_number(value: Any) -> bool:
    return type(value) is int or type(value) is float and math.isfinite(value)


def _filter_text(value: Any) -> str | None:
    if value is None:
        return "null"
    if isinstance(value, str):
        return value
    if type(value) is bool:
        return "true" if value else "false"
    if _is_finite_number(value):
        return json.dumps(value, separators=(",", ":"))
    return None


def _filter_items(items: Any, config: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise ValueError("Filter items requires a list of records.")
    if any(not isinstance(item, dict) for item in items):
        raise ValueError("Filter items requires every list entry to be an object.")
    field = config["field"]
    operator = config["operator"]
    expected = config.get("value")
    filtered: list[dict[str, Any]] = []
    for item in items:
        exists = field in item
        actual = item.get(field)
        if operator == "exists":
            matches = exists
        elif operator == "not_exists":
            matches = not exists
        elif not exists:
            matches = operator == "not_equals"
        elif operator == "contains":
            matches = isinstance(actual, str) and expected in actual
        elif operator == "equals":
            matches = _filter_text(actual) == expected
        else:
            matches = _filter_text(actual) != expected
        if matches:
            filtered.append(item)
    return filtered


def _sort_items(items: Any, config: dict[str, Any]) -> list[dict[str, Any]]:
    if not isinstance(items, list):
        raise ValueError("Sort items requires a list of records.")
    if any(not isinstance(item, dict) for item in items):
        raise ValueError("Sort items requires every list entry to be an object.")

    field = config["field"]
    present: list[tuple[dict[str, Any], Any]] = []
    missing: list[dict[str, Any]] = []
    value_type: str | None = None
    for item in items:
        value = item.get(field)
        if field not in item or value is None:
            missing.append(item)
            continue
        if type(value) is bool:
            current_type = "boolean"
        elif _is_finite_number(value):
            current_type = "number"
        elif isinstance(value, str):
            current_type = "text"
        else:
            raise ValueError("Sort values must be text, numbers, or booleans.")
        if value_type is not None and current_type != value_type:
            raise ValueError("Sort values must use the same data type.")
        value_type = current_type
        present.append((item, value))

    def sort_key(entry: tuple[dict[str, Any], Any]) -> Any:
        value = entry[1]
        if value_type == "text":
            return value.casefold()
        return value

    present.sort(key=sort_key, reverse=config["direction"] == "desc")
    return [item for item, _ in present] + missing


def _rename_fields(value: Any, config: dict[str, Any]) -> Any:
    if isinstance(value, dict):
        items = [value]
        return_list = False
    elif isinstance(value, list):
        items = value
        return_list = True
    else:
        raise ValueError("Rename a field requires an object or a list of objects.")
    if any(not isinstance(item, dict) for item in items):
        raise ValueError("Rename a field requires every list entry to be an object.")

    source_field = config["source_field"]
    target_field = config["target_field"]
    renamed: list[dict[str, Any]] = []
    for item in items:
        if source_field not in item:
            renamed.append(item)
            continue
        if target_field in item:
            raise ValueError("The new field name already exists and would overwrite data.")
        result = {key: item_value for key, item_value in item.items() if key != source_field}
        result[target_field] = item[source_field]
        renamed.append(result)
    return renamed if return_list else renamed[0]


def run_data_operation(node_type: str, config: dict[str, Any], input_value: Any) -> Any:
    validated = validate_data_config(node_type, config)
    if node_type == "logic.filter":
        return _filter_items(input_value, validated)
    if node_type == "data.sort":
        return _sort_items(input_value, validated)
    if node_type == "data.limit":
        if not isinstance(input_value, list):
            raise ValueError("Limit items requires a list.")
        return input_value[:validated["limit"]]
    return _rename_fields(input_value, validated)


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request: Any, file: Any, code: int, message: str, headers: Any, new_url: str) -> None:
        return None


def _call_egress_proxy(
    node_id: str,
    node_type: str,
    config: dict[str, Any],
    input_data: Any = None,
) -> Any:
    proxy_url = os.environ.get("STURDY_EGRESS_PROXY_URL", "")
    grant = os.environ.get("STURDY_EGRESS_GRANT", "")
    parsed_proxy_url = urlsplit(proxy_url)
    if (
        parsed_proxy_url.scheme != "http"
        or parsed_proxy_url.hostname != "sturdy-egress-proxy"
        or parsed_proxy_url.port != 8080
        or parsed_proxy_url.path not in {"", "/"}
        or parsed_proxy_url.query
        or parsed_proxy_url.fragment
        or not grant
    ):
        raise ValueError("The restricted provider proxy is not configured for this execution.")

    request_payload = {
        "node_id": node_id,
        "node_type": node_type,
        "config": config,
    }
    if node_type in AI_NODE_TYPES | HTTP_NODE_TYPES and input_data is not None:
        input_bytes = json.dumps(input_data, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(input_bytes) > 16 * 1024:
            raise ValueError("Connected input data exceeds the 16 KiB provider request limit.")
        request_payload["input_data"] = input_data
    payload = json.dumps(request_payload, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    request = urllib.request.Request(
        f"{proxy_url.rstrip('/')}/v1/operations",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "X-Sturdy-Execution-Grant": grant,
        },
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirectHandler())
    try:
        with opener.open(request, timeout=20) as response:
            result_bytes = response.read(MAX_PROVIDER_RESPONSE_BYTES + 1)
    except urllib.error.HTTPError as error:
        raise ValueError(f"The provider proxy rejected the operation (HTTP {error.code}).") from error
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise ValueError("The restricted provider proxy could not complete the operation.") from error

    if len(result_bytes) > MAX_PROVIDER_RESPONSE_BYTES:
        raise ValueError("Provider response exceeds the sandbox output limit.")
    try:
        result = json.loads(result_bytes)
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise ValueError("The provider proxy returned an invalid response.") from error
    if not isinstance(result, dict) or "output" not in result:
        raise ValueError("The provider proxy returned an invalid response.")
    return result["output"]


def _handle_manual_trigger(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    return step_input


def _handle_set_value(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    return {"value": config.get("value")}


def _handle_provider_operation(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    validate_provider_config(node_type, config)
    return _call_egress_proxy(node_id, node_type, config)


def _handle_ai_model(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    validate_ai_model_config(config)
    return _call_egress_proxy(node_id, node_type, config, step_input)


def _handle_http_request(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    validated = validate_http_request_config(config)
    if validated["use_input_as_body"] and step_input is None:
        raise ValueError("Connect a previous step before using its output as the HTTP request body.")
    return _call_egress_proxy(node_id, node_type, config, step_input if validated["use_input_as_body"] else None)


def _handle_data_operation(node_id: str, node_type: str, config: dict[str, Any], step_input: Any) -> Any:
    return run_data_operation(node_type, config, step_input)


NODE_HANDLERS = {
    "trigger.manual": _handle_manual_trigger,
    "action.set": _handle_set_value,
    "ai.model": _handle_ai_model,
    "action.http": _handle_http_request,
    **{node_type: _handle_provider_operation for node_type in PROVIDER_OPERATIONS},
    **{node_type: _handle_data_operation for node_type in DATA_OPERATIONS},
}


def _ordered_nodes(definition: dict[str, Any]) -> list[dict[str, Any]]:
    nodes = definition.get("nodes", [])
    connections = definition.get("connections", [])
    by_id = {node["id"]: node for node in nodes}
    if len(by_id) != len(nodes):
        raise ValueError("Node IDs must be unique.")

    outgoing: dict[str, list[str]] = {node_id: [] for node_id in by_id}
    incoming: dict[str, int] = {node_id: 0 for node_id in by_id}
    for edge in connections:
        source = edge["source"]
        target = edge["target"]
        if source not in by_id or target not in by_id:
            raise ValueError("Every connection must reference an existing node.")
        outgoing[source].append(target)
        incoming[target] += 1

    ready = [node["id"] for node in nodes if incoming[node["id"]] == 0]
    ordered: list[dict[str, Any]] = []
    while ready:
        node_id = ready.pop(0)
        ordered.append(by_id[node_id])
        for target in outgoing[node_id]:
            incoming[target] -= 1
            if incoming[target] == 0:
                ready.append(target)

    if len(ordered) != len(nodes):
        raise ValueError("Workflow connections contain a cycle.")
    return ordered


def run_workflow(
    definition: dict[str, Any],
    trigger_payload: Any,
    single_step: dict[str, Any] | None = None,
) -> dict[str, Any]:
    input_size = len(json.dumps({"definition": definition, "trigger_payload": trigger_payload, "single_step": single_step}).encode("utf-8"))
    if input_size > MAX_INPUT_BYTES:
        raise ValueError("Workflow input exceeds the sandbox limit.")

    ordered = _ordered_nodes(definition)
    edges = definition.get("connections", [])
    incoming: dict[str, list[str]] = {node["id"]: [] for node in ordered}
    outgoing: dict[str, list[str]] = {node["id"]: [] for node in ordered}
    for edge in edges:
        incoming[edge["target"]].append(edge["source"])
        outgoing[edge["source"]].append(edge["target"])

    if single_step is not None:
        if (
            not isinstance(single_step, dict)
            or set(single_step) != {"node_id", "input"}
            or len(ordered) != 1
            or ordered[0]["id"] != single_step.get("node_id")
            or ordered[0].get("type") not in set(NODE_HANDLERS) - {"trigger.manual"}
        ):
            raise ValueError("The requested workflow step cannot be replayed.")
    else:
        manual_triggers = [node["id"] for node in ordered if node["type"] == "trigger.manual"]
        if len(manual_triggers) != 1 or incoming[manual_triggers[0]]:
            raise ValueError("A workflow run needs one manual trigger at its start.")
        reachable = {manual_triggers[0]}
        pending = [manual_triggers[0]]
        while pending:
            for target in outgoing[pending.pop(0)]:
                if target not in reachable:
                    reachable.add(target)
                    pending.append(target)
        if len(reachable) != len(ordered):
            raise ValueError("Every workflow node must be connected to the manual trigger.")

        for node in ordered:
            if has_node_input_mappings(node["type"], node.get("config", {})) and len(incoming[node["id"]]) != 1:
                raise ValueError("A mapped input reference requires one connected previous step.")

    outputs: dict[str, Any] = {}
    steps: list[dict[str, Any]] = []
    execution_status = "succeeded"

    for node in ordered:
        started_at = _now()
        parents = incoming[node["id"]]
        if single_step is not None:
            step_input = single_step["input"]
        elif not parents:
            step_input: Any = trigger_payload
        elif len(parents) == 1:
            step_input = outputs[parents[0]]
        else:
            step_input = {parent: outputs[parent] for parent in parents}

        try:
            node_type = node["type"]
            config = node.get("config", {})
            validate_node_config(node_type, config, require_required=True)
            if has_node_input_mappings(node_type, config):
                config = resolve_node_input_mappings(node_type, config, step_input)
                validate_node_config(node_type, config, require_required=True)
            handler = NODE_HANDLERS.get(node_type)
            if handler is None:
                raise ValueError(f"Node type '{node_type}' is not enabled in this execution build.")
            output = handler(node["id"], node_type, config, step_input)
            outputs[node["id"]] = output
            steps.append({
                "node_id": node["id"],
                "status": "succeeded",
                "input": step_input,
                "output": output,
                "error": None,
                "started_at": started_at,
                "finished_at": _now(),
            })
        except (KeyError, TypeError, ValueError) as error:
            steps.append({
                "node_id": node["id"],
                "status": "failed",
                "input": step_input,
                "output": None,
                "error": {"field": "type", "message": str(error)},
                "started_at": started_at,
                "finished_at": _now(),
            })
            execution_status = "failed"
            break

    result = {"status": execution_status, "steps": steps, "outputs": outputs}
    if len(json.dumps(result).encode("utf-8")) > MAX_OUTPUT_BYTES:
        raise ValueError("Workflow output exceeds the sandbox limit.")
    return result


def main() -> int:
    raw_input = sys.stdin.buffer.read(MAX_INPUT_BYTES + 1)
    if len(raw_input) > MAX_INPUT_BYTES:
        sys.stderr.write("Sandbox input exceeds the configured limit.\n")
        return 2
    try:
        request = json.loads(raw_input)
        result = run_workflow(request["definition"], request.get("trigger_payload", {}), request.get("single_step"))
        serialized = json.dumps(result, separators=(",", ":")).encode("utf-8")
        if len(serialized) > MAX_OUTPUT_BYTES:
            sys.stderr.write("Sandbox output exceeds the configured limit.\n")
            return 2
        sys.stdout.buffer.write(serialized)
        return 0
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as error:
        sys.stderr.write(f"Sandbox could not run the workflow: {error}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())