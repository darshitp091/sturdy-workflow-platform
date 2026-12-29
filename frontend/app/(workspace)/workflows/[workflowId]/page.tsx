"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import type { DragEvent, KeyboardEvent, PointerEvent } from "react";
import { ConnectUI } from "@nangohq/frontend/dist/connectUI.js";

import { useAuth } from "@/components/auth-provider";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { ProviderLogo } from "@/components/provider-logo";
import { apiRequest, normalizeWorkflowDefinition, type Execution, type ExecutionStep, type ProviderCatalogEntry, type Workflow, type WorkflowCapabilities, type WorkflowDefinition, type WorkflowDraftHandoff, type WorkflowDraftReady, type WorkflowNode, type WorkflowNodeCapability, type WorkflowNodeSetupNotice } from "@/lib/api";
import { applyNodeCapabilities, matchesNodeSearch, nodeCategories, suggestNodeSearch, workflowNodeCatalog, type NodeAvailability, type NodeCategory, type WorkflowNodeCatalogItem } from "@/lib/workflow-node-catalog";

const emptyDefinition: WorkflowDefinition = { nodes: [], connections: [] };
const MIN_CANVAS_WIDTH = 1480;
const MIN_CANVAS_HEIGHT = 900;
const MAX_CANVAS_DIMENSION = 20000;
const nodeWidth = 244;
const nodeHeight = 112;
const coreNodeTypes = new Set([
  "trigger.manual",
  "action.set",
  "logic.filter",
  "data.sort",
  "data.limit",
  "data.rename_fields",
  "ai.model",
  "action.http",
]);
const appNodeTemplates = new Map(workflowNodeCatalog.filter((node) => node.category === "Apps").map((node) => [node.type, node]));
const nonAppNodeCatalog = workflowNodeCatalog.filter((node) => node.category !== "Apps");
const availabilityLabel: Record<NodeAvailability, string> = {
  live: "Live",
  needs_connection: "Needs connection",
  coming_soon: "Coming soon",
};

function localDateTimeInput(value: unknown): string {
  if (typeof value !== "string" || !value) return "";
  const timestamp = Date.parse(value);
  if (Number.isNaN(timestamp)) return "";
  const date = new Date(timestamp);
  return new Date(timestamp - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function isoDateTimeValue(value: string): string {
  if (!value) return "";
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "" : date.toISOString();
}

type ValidationResult = { errors: string[]; isValid: boolean };
type NodeDrag = { id: string; pointerId: number; clientX: number; clientY: number; x: number; y: number };
type WorkspaceConnection = { id: string; provider: string; nango_integration_id: string | null; created_at: string };
type ConnectionsResponse = { connections: WorkspaceConnection[]; can_manage: boolean };
type ConnectSessionResponse = { token: string; expires_at: string | null };
type NangoConnectUI = ConnectUI;
type EditorPanelTab = "build" | "history";
type AIProviderStatus = { provider: string; display_name: string; configured: boolean };
type AIProviderModel = { id: string; name: string };
const AI_PROVIDER_OPTIONS: AIProviderStatus[] = [
  { provider: "openai", display_name: "OpenAI", configured: false },
  { provider: "anthropic", display_name: "Anthropic", configured: false },
  { provider: "openrouter", display_name: "OpenRouter", configured: false },
  { provider: "mistral", display_name: "Mistral", configured: false },
  { provider: "deepseek", display_name: "DeepSeek", configured: false },
  { provider: "glm", display_name: "GLM (Zhipu AI)", configured: false },
];

function buildWorkflowCatalog(providers: ProviderCatalogEntry[], capabilities: WorkflowNodeCapability[]): WorkflowNodeCatalogItem[] {
  const capabilityByType = new Map(capabilities.map((capability) => [capability.type, capability]));
  const appNodes = providers.filter((provider) => provider.connectable).flatMap((provider) => {
    const registeredOperations = (provider.registered_operations ?? provider.runnable_operations).filter((operation) =>
      capabilityByType.get(operation.type)?.provider === provider.provider,
    );
    const searchTerms = [
      provider.provider,
      ...provider.categories,
      provider.auth_mode,
      ...provider.integrations.map((integration) => integration.display_name),
    ];
    const providerDetails = {
      provider: provider.provider,
      logoUrl: provider.logo_url,
      searchTerms,
      nangoProviderAvailable: true,
      nangoConnectable: true,
      nangoIntegrationCount: provider.integrations.length,
      authMode: provider.auth_mode,
    };

    if (!registeredOperations.length) {
      return [{
        type: `connector.${provider.provider}`,
        title: provider.display_name,
        category: "Apps" as const,
        description: `Connect ${provider.display_name}. Workflow steps for this app aren’t available yet.`,
        icon: provider.display_name.slice(0, 1).toUpperCase() || "↗",
        availability: "coming_soon" as const,
        connectorOnly: true,
        ...providerDetails,
      }];
    }

    return registeredOperations.map((operation) => {
      const template = appNodeTemplates.get(operation.type);
      const capability = capabilityByType.get(operation.type);
      return {
        ...template,
        type: operation.type,
        title: template?.title ?? `${provider.display_name} · ${operation.title}`,
        category: "Apps" as const,
        description: template?.description ?? `Use ${operation.title} with a connected ${provider.display_name} account.`,
        icon: template?.icon ?? (provider.display_name.slice(0, 1).toUpperCase() || "↗"),
        availability: capability?.availability ?? "coming_soon" as const,
        ...providerDetails,
      };
    });
  });
  return applyNodeCapabilities([...nonAppNodeCatalog, ...appNodes], capabilities);
}

function nodeSubgroup(node: WorkflowNodeCatalogItem): string {
  if (node.category === "Apps") {
    const categories = `${node.title} ${(node.searchTerms ?? []).join(" ")}`.toLowerCase().replace(/[_-]+/g, " ");
    if (/developer|dev tools|github|gitlab|database|postgres|mysql/.test(categories)) return "Dev Tools";
    if (/finance|payment|accounting|stripe/.test(categories)) return "Finance";
    if (/crm|salesforce|hubspot|pipedrive/.test(categories)) return "CRM";
    if (/communication|messaging|chat|slack|discord|telegram/.test(categories)) return "Communication";
    if (/productivity|project management|document|notion|airtable|google/.test(categories)) return "Productivity";
    return "Other apps";
  }
  if (node.category === "Triggers") return node.type === "trigger.manual" ? "Manual start" : "Events and schedules";
  if (node.category === "Logic & Control") {
    if (node.type === "logic.filter") return "Filter records";
    if (["logic.if", "logic.switch"].includes(node.type)) return "Branches and conditions";
    if (["logic.merge", "logic.loop", "logic.aggregate"].includes(node.type)) return "Items and batches";
    return "Pauses and outcomes";
  }
  if (node.category === "Data & Transform") {
    if (["action.set", "data.rename_fields", "data.sort", "data.limit", "data.split_out"].includes(node.type)) return "Shape and organize data";
    return "Requests and parsing";
  }
  return node.type === "ai.memory" ? "Context and memory" : "Models and agents";
}

function nodeLabel(node: WorkflowNode): string {
  if (node.type === "action.set" && node.config.label === "Set a value") return "Edit Fields";
  return typeof node.config.label === "string" && node.config.label.trim() ? node.config.label : node.type;
}

function nodeAvailability(
  item: WorkflowNodeCatalogItem,
  runnableNodeTypes: Set<string>,
  connections: WorkspaceConnection[],
): NodeAvailability {
  if (item.connectorOnly) return "coming_soon";
  if (!item.provider || !item.type.startsWith("action.")) return item.availability;
  if (!runnableNodeTypes.has(item.type)) return "coming_soon";
  return connections.some((connection) => connection.provider === item.provider && connection.nango_integration_id)
    ? "live"
    : "needs_connection";
}

function nodeHasConnection(node: WorkflowNode, descriptor: WorkflowNodeCatalogItem | undefined, connections: WorkspaceConnection[]): boolean {
  if (!descriptor?.provider) return false;
  const connectionId = node.config.connection_record_id;
  return connections.some((connection) => connection.id === connectionId
    && connection.provider === descriptor.provider
    && Boolean(connection.nango_integration_id));
}

function runtimeNodeStatus(step: ExecutionStep | undefined): "idle" | "running" | "succeeded" | "failed" {
  if (step?.status === "running") return "running";
  if (step?.status === "succeeded") return "succeeded";
  if (step?.status === "failed") return "failed";
  return "idle";
}

function validateDataNode(node: WorkflowNode): string[] {
  const config = node.config;
  if (node.type === "logic.filter") {
    const errors: string[] = [];
    const operator = config.operator;
    const valueOperators = ["equals", "not_equals", "contains"];
    if (typeof config.field !== "string" || !config.field.trim() || config.field.length > 120) errors.push("Enter a field name to filter (up to 120 characters).");
    if (typeof operator !== "string" || ![...valueOperators, "exists", "not_exists"].includes(operator)) {
      errors.push("Choose a supported filter condition.");
    } else if (valueOperators.includes(operator)) {
      if (typeof config.value !== "string" || config.value.length > 2000) errors.push("Enter a text value up to 2,000 characters.");
    } else if ("value" in config) {
      errors.push("Remove the value for an exists condition.");
    }
    return errors;
  }
  if (node.type === "data.sort") {
    const errors: string[] = [];
    if (typeof config.field !== "string" || !config.field.trim() || config.field.length > 120) errors.push("Enter a field name to sort by (up to 120 characters).");
    if (config.direction !== "asc" && config.direction !== "desc") errors.push("Choose ascending or descending order.");
    return errors;
  }
  if (node.type === "data.limit") {
    return typeof config.limit === "number" && Number.isInteger(config.limit) && config.limit >= 0 && config.limit <= 1000
      ? []
      : ["Enter a whole-number item limit from 0 to 1,000."];
  }
  if (node.type === "data.rename_fields") {
    const sourceField = config.source_field;
    const targetField = config.target_field;
    if (typeof sourceField !== "string" || !sourceField.trim() || sourceField.length > 120) return ["Enter the current field name (up to 120 characters)."];
    if (typeof targetField !== "string" || !targetField.trim() || targetField.length > 120) return ["Enter the new field name (up to 120 characters)."];
    return sourceField.trim() === targetField.trim() ? ["The current and new field names must be different."] : [];
  }
  return [];
}

const INPUT_MAPPING_TOKEN_PATTERN = /\{\{input#([^{}]{0,256})\}\}/g;
const INPUT_MAPPING_INTENT_PATTERN = /\{\{\s*(?:input|nodes?|steps?)\b|\$\{|\$ref\b/i;
const JSON_POINTER_PATTERN = /^(?:\/(?:[^~/{}]|~[01])*)*$/;

function inspectInputMappings(value: unknown): { count: number; invalid: boolean } {
  if (typeof value === "string") {
    const matches = [...value.matchAll(INPUT_MAPPING_TOKEN_PATTERN)];
    const invalidPointer = matches.some((match) => {
      const pointer = match[1] ?? "";
      return pointer.length > 256 || !JSON_POINTER_PATTERN.test(pointer) || pointer.split("/").length - 1 > 16;
    });
    return {
      count: matches.length,
      invalid: invalidPointer || INPUT_MAPPING_INTENT_PATTERN.test(value.replace(INPUT_MAPPING_TOKEN_PATTERN, "")),
    };
  }
  if (Array.isArray(value)) {
    const results = value.map(inspectInputMappings);
    return { count: results.reduce((total, result) => total + result.count, 0), invalid: results.some((result) => result.invalid) };
  }
  if (value && typeof value === "object") {
    const results = Object.values(value).map(inspectInputMappings);
    return { count: results.reduce((total, result) => total + result.count, 0), invalid: results.some((result) => result.invalid) };
  }
  return { count: 0, invalid: false };
}

function isExactInputMapping(value: unknown): boolean {
  return typeof value === "string" && /^\{\{input#[^{}]{0,256}\}\}$/.test(value);
}

function validateDefinition(
  definition: WorkflowDefinition,
  runnableNodeTypes: Set<string>,
  supportedTypes: Set<string>,
  providerNodeByType: Map<string, WorkflowNodeCatalogItem>,
  nodeCapabilityByType: Map<string, WorkflowNodeCapability>,
  approvedHttpHosts: string[],
): ValidationResult {
  const { nodes, connections } = definition;
  const errors: string[] = [];
  if (!nodes.length) return { errors: ["Add a manual trigger before running this workflow."], isValid: false };

  const nodeIds = new Set(nodes.map((node) => node.id));
  const mappedFieldsByNode = new Map<string, Set<string>>();
  if (nodeIds.size !== nodes.length) errors.push("Every workflow node must have a unique ID.");
  const triggerNodes = nodes.filter((node) => node.type === "trigger.manual");
  if (triggerNodes.length !== 1) {
    errors.push(triggerNodes.length ? "Use exactly one manual trigger." : "Add one manual trigger to start the workflow.");
  }
  if (nodes.some((node) => !supportedTypes.has(node.type))) {
    errors.push("This workflow contains a step that can’t run yet.");
  }
  for (const node of nodes) {
    errors.push(...validateDataNode(node));
    const mappingFields = new Set(nodeCapabilityByType.get(node.type)?.data_mapping_fields ?? []);
    const mappedFields = new Set<string>();
    for (const [field, value] of Object.entries(node.config)) {
      const mapping = inspectInputMappings(value);
      if (mapping.invalid) errors.push(`${nodeLabel(node)} contains an invalid input mapping reference.`);
      if (mapping.count) {
        mappedFields.add(field);
        if (!mappingFields.has(field)) errors.push(`${nodeLabel(node)} does not support mapped input in “${field}”.`);
      }
    }
    mappedFieldsByNode.set(node.id, mappedFields);
    const isMapped = (field: string) => mappedFields.has(field) && mappingFields.has(field);
    if (node.type === "ai.model") {
      if (typeof node.config.provider !== "string" || !["openai", "anthropic", "openrouter", "mistral", "deepseek", "glm"].includes(node.config.provider)) errors.push("Choose a supported AI provider.");
      if (typeof node.config.model !== "string" || !/^[A-Za-z0-9._:/-]{1,200}$/.test(node.config.model)) errors.push("Choose a model from the selected provider.");
      if (!isMapped("prompt") && (typeof node.config.prompt !== "string" || !node.config.prompt.trim())) errors.push("Enter an AI prompt.");
      if (node.config.max_tokens !== undefined && (typeof node.config.max_tokens !== "number" || !Number.isInteger(node.config.max_tokens) || node.config.max_tokens < 1 || node.config.max_tokens > 8192)) errors.push("Choose an output limit from 1 to 8,192 tokens.");
      continue;
    }
    if (node.type === "action.http") {
      const host = node.config.host;
      const method = node.config.method;
      const path = node.config.path;
      if (typeof host !== "string" || !/^(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(host) || !approvedHttpHosts.includes(host)) errors.push("Choose an exact hostname from the administrator-approved HTTP list.");
      if (method !== "GET" && method !== "POST") errors.push("Choose GET or POST.");
      if (typeof path !== "string" || !path.startsWith("/") || path.startsWith("//") || /[?#%\\\r\n\0]/.test(path) || path.split("/").some((part) => part === "." || part === "..")) errors.push("Enter a relative path without query, fragment, escape, or traversal segments.");
      if (!isExactInputMapping(node.config.query_params_json)) {
        try {
          const query: unknown = node.config.query_params_json ? JSON.parse(String(node.config.query_params_json)) : {};
          if (!query || typeof query !== "object" || Array.isArray(query) || Object.keys(query).length > 30) errors.push("Enter query parameters as a JSON object with up to 30 fields.");
        } catch {
          errors.push("Enter query parameters as valid JSON.");
        }
      }
      const useInput = node.config.use_input_as_body === true;
      if (node.config.use_input_as_body !== undefined && typeof node.config.use_input_as_body !== "boolean") errors.push("Choose whether to use the connected input as the request body.");
      if (method === "GET" && (useInput || Boolean(String(node.config.body_json ?? "").trim()))) errors.push("GET requests cannot include a request body.");
      if (useInput && String(node.config.body_json ?? "").trim()) errors.push("Choose connected input or a fixed JSON body, not both.");
      if (String(node.config.body_json ?? "").trim() && !isExactInputMapping(node.config.body_json)) {
        try { JSON.parse(String(node.config.body_json)); } catch { errors.push("Enter the request body as valid JSON."); }
      }
      if (useInput && !connections.some((connection) => connection.target === node.id)) errors.push("Connect a previous step to provide the HTTP request body.");
      if (node.config.accept !== undefined && node.config.accept !== "application/json" && node.config.accept !== "text/plain") errors.push("Choose JSON or plain text as the response format.");
      continue;
    }
    const operation = providerNodeByType.get(node.type);
    if (!operation) continue;
    if (!runnableNodeTypes.has(node.type)) {
      errors.push(`${operation.title.split(" · ")[0]} workflow steps aren’t available yet.`);
    }
    if (node.type === "action.google_sheets.append_row") {
      if (typeof node.config.spreadsheet_id !== "string" || !node.config.spreadsheet_id.trim()) errors.push("Enter a Google spreadsheet ID.");
      if (typeof node.config.range !== "string" || !node.config.range.trim()) errors.push("Enter a Google Sheets range.");
      if (!isMapped("values") && (!Array.isArray(node.config.values) || !node.config.values.length)) errors.push("Add at least one cell value for the new row.");
    } else if (node.type === "action.google_sheets.read_rows") {
      if (typeof node.config.spreadsheet_id !== "string" || !node.config.spreadsheet_id.trim()) errors.push("Enter a Google spreadsheet ID.");
      if (typeof node.config.range !== "string" || !node.config.range.trim()) errors.push("Enter a Google Sheets range.");
      if (node.config.value_render_option !== undefined && !["FORMATTED_VALUE", "UNFORMATTED_VALUE", "FORMULA"].includes(String(node.config.value_render_option))) errors.push("Choose a supported value format.");
    } else if (node.type === "action.slack.send_message") {
      if (typeof node.config.channel !== "string" || !/^[A-Z0-9]{2,80}$/.test(node.config.channel)) errors.push("Enter a Slack channel ID.");
      if (typeof node.config.text !== "string" || !node.config.text.trim()) errors.push("Enter a Slack message.");
    } else if (node.type === "action.gmail.send_email") {
      if (!isMapped("to") && (typeof node.config.to !== "string" || !/^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/.test(node.config.to))) errors.push("Enter one valid recipient email address.");
      if (!isMapped("subject") && (typeof node.config.subject !== "string" || !node.config.subject.trim() || /[\r\n]/.test(node.config.subject))) errors.push("Enter an email subject without line breaks.");
      if (!isMapped("body") && (typeof node.config.body !== "string" || !node.config.body.trim())) errors.push("Enter an email message body.");
    } else if (node.type === "action.google_calendar.create_event") {
      const start = typeof node.config.start === "string" ? Date.parse(node.config.start) : Number.NaN;
      const end = typeof node.config.end === "string" ? Date.parse(node.config.end) : Number.NaN;
      if (typeof node.config.calendar_id !== "string" || !/^[A-Za-z0-9._%+-]{1,320}$/.test(node.config.calendar_id) || [".", ".."].includes(node.config.calendar_id)) errors.push("Enter a valid Google Calendar ID or use primary.");
      if (!isMapped("summary") && (typeof node.config.summary !== "string" || !node.config.summary.trim())) errors.push("Enter an event title.");
      if (!isMapped("start") && (!Number.isFinite(start) || !/(Z|[+-]\d{2}:\d{2})$/.test(String(node.config.start)))) errors.push("Choose a start time with a time zone.");
      if (!isMapped("end") && (!Number.isFinite(end) || !/(Z|[+-]\d{2}:\d{2})$/.test(String(node.config.end)))) errors.push("Choose an end time with a time zone.");
      if (!isMapped("start") && !isMapped("end") && Number.isFinite(start) && Number.isFinite(end) && end <= start) errors.push("Event end must be after the start.");
    } else if (node.type === "action.notion.create_page") {
      if (typeof node.config.parent_page_id !== "string" || !/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(node.config.parent_page_id)) errors.push("Enter a Notion parent page ID.");
      if (!isMapped("title") && (typeof node.config.title !== "string" || !node.config.title.trim())) errors.push("Enter a page title.");
      if (!isMapped("content") && node.config.content !== undefined && typeof node.config.content !== "string") errors.push("Enter valid page content.");
    } else if (node.type === "action.airtable.create_record") {
      if (typeof node.config.base_id !== "string" || !/^app[A-Za-z0-9]{10,40}$/.test(node.config.base_id)) errors.push("Enter a valid Airtable base ID.");
      if (typeof node.config.table !== "string" || !node.config.table.trim() || /[\/\\\r\n\0]/.test(node.config.table)) errors.push("Enter a valid Airtable table name or ID.");
      if (!isMapped("fields_json")) {
        try {
          const fields: unknown = JSON.parse(String(node.config.fields_json ?? ""));
          if (!fields || typeof fields !== "object" || Array.isArray(fields) || Object.values(fields as Record<string, unknown>).length === 0 || Object.values(fields as Record<string, unknown>).some((value) => value !== null && typeof value === "object")) errors.push("Enter Airtable fields as a non-empty JSON object of scalar values.");
        } catch {
          errors.push("Enter Airtable fields as valid JSON.");
        }
      }
    } else if (node.type === "action.telegram.send_message") {
      if (typeof node.config.chat_id !== "string" || !/^(?:-?\d{1,20}|@[A-Za-z0-9_]{5,32})$/.test(node.config.chat_id)) errors.push("Enter a Telegram chat ID or channel username.");
      if (!isMapped("text") && (typeof node.config.text !== "string" || !node.config.text.trim())) errors.push("Enter a Telegram message.");
    } else if (node.type === "action.discord.send_message") {
      if (typeof node.config.channel_id !== "string" || !/^\d{17,20}$/.test(node.config.channel_id)) errors.push("Enter a Discord channel ID.");
      if (!isMapped("content") && (typeof node.config.content !== "string" || !node.config.content.trim())) errors.push("Enter a Discord message.");
    } else if (node.type === "action.stripe.create_customer") {
      if (!isMapped("email") && (typeof node.config.email !== "string" || !/^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$/.test(node.config.email))) errors.push("Enter a valid customer email address.");
    } else if (node.type === "action.stripe.create_payment_link") {
      if (typeof node.config.price_id !== "string" || !/^price_[A-Za-z0-9]{6,100}$/.test(node.config.price_id)) errors.push("Enter a valid price ID.");
      if (!isMapped("quantity") && (typeof node.config.quantity !== "number" || !Number.isInteger(node.config.quantity) || node.config.quantity < 1 || node.config.quantity > 100)) errors.push("Enter a quantity from 1 to 100.");
    } else if (node.type === "action.supabase.insert_row") {
      if (typeof node.config.table !== "string" || !/^[A-Za-z_][A-Za-z0-9_]{0,62}$/.test(node.config.table)) errors.push("Enter a valid Supabase table name.");
      if (!isMapped("values_json")) {
        try {
          const values: unknown = JSON.parse(String(node.config.values_json ?? ""));
          if (!values || typeof values !== "object" || Array.isArray(values) || Object.keys(values).length === 0 || Object.values(values as Record<string, unknown>).some((value) => value !== null && typeof value === "object")) errors.push("Enter a non-empty JSON object of scalar row values.");
        } catch {
          errors.push("Enter row values as valid JSON.");
        }
      }
    } else if (node.type === "action.supabase.read_rows") {
      if (typeof node.config.table !== "string" || !/^[A-Za-z_][A-Za-z0-9_]{0,62}$/.test(node.config.table)) errors.push("Enter a valid Supabase table name.");
      const columns = typeof node.config.select_columns === "string" ? node.config.select_columns.split(",").map((column) => column.trim()) : [];
      if (!columns.length || columns.length > 20 || columns.some((column) => column !== "*" && !/^[A-Za-z_][A-Za-z0-9_]{0,62}$/.test(column))) errors.push("Choose * or up to 20 column names.");
      if (typeof node.config.limit !== "number" || !Number.isInteger(node.config.limit) || node.config.limit < 1 || node.config.limit > 500) errors.push("Choose a row limit from 1 to 500.");
      const filterColumn = String(node.config.filter_column ?? "");
      const filterOperator = String(node.config.filter_operator ?? "");
      const filterValue = String(node.config.filter_value ?? "");
      if ([filterColumn, filterOperator, filterValue].some(Boolean) || isMapped("filter_value")) {
        if (!/^[A-Za-z_][A-Za-z0-9_]{0,62}$/.test(filterColumn)) errors.push("Enter a valid filter column.");
        if (!["eq", "neq", "gt", "gte", "lt", "lte", "is"].includes(filterOperator)) errors.push("Choose a supported filter operator.");
        if (!isMapped("filter_value") && !/^[A-Za-z0-9_@.-]{1,200}$/.test(filterValue)) errors.push("Enter a simple filter value.");
        if (!isMapped("filter_value") && filterOperator === "is" && !["true", "false", "null"].includes(filterValue)) errors.push("The is filter accepts true, false, or null.");
      }
    }
  }

  const outgoing = new Map(nodes.map((node) => [node.id, [] as string[]]));
  const incomingCount = new Map(nodes.map((node) => [node.id, 0]));
  const seenConnections = new Set<string>();
  for (const connection of connections) {
    const key = `${connection.source}:${connection.target}`;
    if (!nodeIds.has(connection.source) || !nodeIds.has(connection.target)) {
      errors.push("Every connection must point to an existing node.");
      continue;
    }
    if (connection.source === connection.target) {
      errors.push("A node cannot connect to itself.");
      continue;
    }
    if (seenConnections.has(key)) {
      errors.push("Remove duplicate connections between the same nodes.");
      continue;
    }
    seenConnections.add(key);
    outgoing.get(connection.source)?.push(connection.target);
    incomingCount.set(connection.target, (incomingCount.get(connection.target) ?? 0) + 1);
  }

  for (const node of nodes) {
    if (mappedFieldsByNode.get(node.id)?.size && incomingCount.get(node.id) !== 1) {
      errors.push(`${nodeLabel(node)} needs exactly one connected previous step to use input mappings.`);
    }
  }

  if (triggerNodes.length === 1 && (incomingCount.get(triggerNodes[0].id) ?? 0) > 0) {
    errors.push("The manual trigger must be the first node and cannot have an incoming connection.");
  }

  const pendingIncoming = new Map(incomingCount);
  const ready = nodes.filter((node) => pendingIncoming.get(node.id) === 0).map((node) => node.id);
  let orderedCount = 0;
  while (ready.length) {
    const nodeId = ready.shift();
    if (!nodeId) continue;
    orderedCount += 1;
    for (const target of outgoing.get(nodeId) ?? []) {
      const nextCount = (pendingIncoming.get(target) ?? 0) - 1;
      pendingIncoming.set(target, nextCount);
      if (nextCount === 0) ready.push(target);
    }
  }
  if (orderedCount !== nodes.length) errors.push("Workflow connections contain a loop. Remove an edge to continue.");

  if (triggerNodes.length === 1) {
    const reachable = new Set<string>([triggerNodes[0].id]);
    const pending = [triggerNodes[0].id];
    while (pending.length) {
      const current = pending.shift();
      if (!current) continue;
      for (const target of outgoing.get(current) ?? []) {
        if (!reachable.has(target)) {
          reachable.add(target);
          pending.push(target);
        }
      }
    }
    if (reachable.size !== nodes.length) errors.push("Connect every node to the manual trigger before running.");
  }

  return { errors: [...new Set(errors)], isValid: errors.length === 0 };
}

export default function WorkflowEditorPage() {
  const params = useParams<{ workflowId: string }>();
  const router = useRouter();
  const { accessToken, user } = useAuth();
  const canvasRef = useRef<HTMLDivElement>(null);
  const nodeDrag = useRef<NodeDrag | null>(null);
  const connectUI = useRef<NangoConnectUI | null>(null);
  const connectionCompleted = useRef(false);
  const aiBuildStartedFor = useRef<string | null>(null);
  const aiBuildCancelled = useRef(false);
  const activeWorkflowId = useRef(params.workflowId);
  const recentNodeTypesRef = useRef<string[]>([]);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [definition, setDefinition] = useState<WorkflowDefinition>(emptyDefinition);
  const canvasWidth = Math.max(MIN_CANVAS_WIDTH, ...definition.nodes.map((node) => Math.ceil(node.position_x + nodeWidth + 120)));
  const canvasHeight = Math.max(MIN_CANVAS_HEIGHT, ...definition.nodes.map((node) => Math.ceil(node.position_y + nodeHeight + 80)));
  const [versions, setVersions] = useState<{ id: string; version_number: number; created_at: string }[]>([]);
  const [connections, setConnections] = useState<WorkspaceConnection[]>([]);
  const [canManageConnections, setCanManageConnections] = useState(false);
  const [providerCatalog, setProviderCatalog] = useState<ProviderCatalogEntry[]>([]);
  const [nodeCapabilities, setNodeCapabilities] = useState<WorkflowNodeCapability[]>([]);
  const [providerCatalogLoaded, setProviderCatalogLoaded] = useState(false);
  const [providerCatalogError, setProviderCatalogError] = useState("");
  const [runnableNodeTypeList, setRunnableNodeTypeList] = useState<string[]>([]);
  const [approvedHttpHosts, setApprovedHttpHosts] = useState<string[]>([]);
  const [aiProviderStatus, setAIProviderStatus] = useState<AIProviderStatus[]>([]);
  const [aiProviderStatusError, setAIProviderStatusError] = useState("");
  const [aiModelOptions, setAIModelOptions] = useState<Record<string, AIProviderModel[]>>({});
  const [aiModelError, setAIModelError] = useState<{ provider: string; message: string } | null>(null);
  const [aiProviderStatusWorkspaceId, setAIProviderStatusWorkspaceId] = useState("");
  const [executionSteps, setExecutionSteps] = useState<ExecutionStep[]>([]);
  const [executionStatus, setExecutionStatus] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [latestExecutionId, setLatestExecutionId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const [connectingProvider, setConnectingProvider] = useState("");
  const [deleteWorkflowOpen, setDeleteWorkflowOpen] = useState(false);
  const [deletingWorkflow, setDeletingWorkflow] = useState(false);
  const [aiBuildState, setAIBuildState] = useState<"idle" | "building" | "complete" | "error">("idle");
  const [aiBuildingNodeId, setAIBuildingNodeId] = useState<string | null>(null);
  const [aiBuildMessage, setAIBuildMessage] = useState("");
  const [aiRequiredSetup, setAIRequiredSetup] = useState<WorkflowNodeSetupNotice[]>([]);
  const [adding, setAdding] = useState(false);
  const [runConnectionWarning, setRunConnectionWarning] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [mappingTargetField, setMappingTargetField] = useState("");
  const [mappingPointer, setMappingPointer] = useState("/email");
  const [appSetupByNodeId, setAppSetupByNodeId] = useState<Record<string, string>>({});
  const [connectionSourceId, setConnectionSourceId] = useState<string | null>(null);
  const [pendingAddSourceId, setPendingAddSourceId] = useState<string | null>(null);
  const [panelTab, setPanelTab] = useState<EditorPanelTab>("build");
  const [openCategories, setOpenCategories] = useState<Record<NodeCategory, boolean>>({
    Triggers: true,
    "Logic & Control": true,
    "Data & Transform": true,
    AI: true,
    Apps: true,
  });
  const [openNodeSubgroups, setOpenNodeSubgroups] = useState<Record<string, boolean>>({});
  const [searchQuery, setSearchQuery] = useState("");
  const [name, setName] = useState("");
  const [recentNodeTypes, setRecentNodeTypes] = useState<string[]>([]);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const recordNodeUsage = useCallback((type: string) => {
    if (!user?.id) return;
    const key = `sturdy:recent-node-types:${user.id}`;
    const next = [type, ...recentNodeTypesRef.current.filter((item) => item !== type)].slice(0, 8);
    recentNodeTypesRef.current = next;
    setRecentNodeTypes(next);
    try { window.localStorage.setItem(key, JSON.stringify(next)); } catch { /* local browser storage may be unavailable */ }
  }, [user]);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => {
      if (!user?.id) { if (active) { recentNodeTypesRef.current = []; setRecentNodeTypes([]); } return; }
      try {
        const recent = JSON.parse(window.localStorage.getItem(`sturdy:recent-node-types:${user.id}`) ?? "[]");
        if (active) {
          recentNodeTypesRef.current = Array.isArray(recent) ? recent.filter((type): type is string => typeof type === "string").slice(0, 8) : [];
          setRecentNodeTypes(recentNodeTypesRef.current);
        }
      } catch {
        if (active) { recentNodeTypesRef.current = []; setRecentNodeTypes([]); }
      }
    }, 0);
    return () => { active = false; window.clearTimeout(timer); };
  }, [user?.id]);

  useEffect(() => {
    activeWorkflowId.current = params.workflowId;
  }, [params.workflowId]);

  useEffect(() => {
    aiBuildCancelled.current = false;
    return () => { aiBuildCancelled.current = true; };
  }, []);

  useEffect(() => {
    return () => {
      connectUI.current?.close();
      connectUI.current = null;
    };
  }, []);

  const constructWorkflowFromDraft = useCallback(async (draft: WorkflowDraftReady, handoffStorageKey: string, handoffToken: string) => {
    if (!workflow || aiBuildCancelled.current || activeWorkflowId.current !== workflow.id) return;
    const targetWorkflowId = workflow.id;
    const isCurrentBuild = () => !aiBuildCancelled.current && activeWorkflowId.current === targetWorkflowId;
    setAIBuildState("building");
    setAIBuildMessage("The validated workflow is being placed on the canvas.");
    setAIRequiredSetup(draft.node_setup_notices);
    setError("");
    setName(draft.name);
    setWorkflow((current) => current ? { ...current, name: draft.name } : current);
    const nextDefinition = normalizeWorkflowDefinition(draft.definition);
    for (let index = 0; index < nextDefinition.nodes.length; index += 1) {
      if (!isCurrentBuild()) return;
      const visibleNodes = nextDefinition.nodes.slice(0, index + 1);
      const visibleIds = new Set(visibleNodes.map((node) => node.id));
      const node = nextDefinition.nodes[index];
      recordNodeUsage(node.type);
      setAIBuildingNodeId(node.id);
      setDefinition({
        nodes: visibleNodes,
        connections: nextDefinition.connections.filter((connection) => visibleIds.has(connection.source) && visibleIds.has(connection.target)),
      });
      setAIBuildMessage(`Adding step ${index + 1} of ${nextDefinition.nodes.length}: ${nodeLabel(node)}.`);
      await new Promise((resolve) => window.setTimeout(resolve, 420));
    }
    if (!isCurrentBuild()) return;
    setAIBuildingNodeId(null);
    setAIBuildState("complete");
    setAIBuildMessage(`${draft.name} is ready to review. Save a version when you’re happy with it.`);
    try { sessionStorage.removeItem(handoffStorageKey); } catch { /* browser storage may be unavailable */ }
    const currentUrl = new URL(window.location.href);
    if (currentUrl.searchParams.get("aiDraft") === handoffToken) {
      currentUrl.searchParams.delete("aiDraft");
      window.history.replaceState(window.history.state, "", `${currentUrl.pathname}${currentUrl.search}${currentUrl.hash}`);
    }
  }, [workflow, recordNodeUsage]);

  useEffect(() => {
    if (!accessToken || !params.workflowId) return;
    let active = true;
    Promise.all([
      apiRequest<Workflow>(`/workflows/${params.workflowId}`, accessToken),
      apiRequest<typeof versions>(`/workflows/${params.workflowId}/versions`, accessToken),
    ]).then(([item, history]) => {
      if (!active) return;
      setWorkflow(item);
      setName(item.name);
      setDefinition(normalizeWorkflowDefinition(item.current_version?.definition));
      setVersions(history);
      void Promise.allSettled([
        apiRequest<ConnectionsResponse>(`/integrations/connections?workspace_id=${encodeURIComponent(item.workspace_id)}`, accessToken),
        apiRequest<ProviderCatalogEntry[]>("/integrations/catalog", accessToken),
        apiRequest<WorkflowCapabilities>(`/workflow/capabilities?workspace_id=${encodeURIComponent(item.workspace_id)}`, accessToken),
      ]).then(([connectionResult, catalogResult, capabilityResult]) => {
        if (!active) return;
        setConnections(connectionResult.status === "fulfilled" ? connectionResult.value.connections : []);
        setCanManageConnections(connectionResult.status === "fulfilled" && connectionResult.value.can_manage);
        const providers = catalogResult.status === "fulfilled" ? catalogResult.value : [];
        const capabilities = capabilityResult.status === "fulfilled" ? capabilityResult.value.nodes : [];
        setApprovedHttpHosts(capabilityResult.status === "fulfilled" ? capabilityResult.value.approved_http_hosts ?? [] : []);
        setProviderCatalog(providers);
        setNodeCapabilities(capabilities);
        setProviderCatalogLoaded(catalogResult.status === "fulfilled" && capabilityResult.status === "fulfilled");
        const catalogUnavailable = capabilityResult.status === "fulfilled" && !capabilityResult.value.catalog_available;
        setProviderCatalogError(catalogResult.status === "rejected" || capabilityResult.status === "rejected" || catalogUnavailable
          ? "The app list isn’t available right now."
          : "");
        setRunnableNodeTypeList(capabilities.filter((capability) => capability.ai_eligible).map((capability) => capability.type));
      });
    }).catch((requestError: unknown) => {
      if (active) setError(requestError instanceof Error ? requestError.message : "Could not load this workflow.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [accessToken, params.workflowId, loadAttempt]);

  useEffect(() => {
    if (!workflow || workflow.id !== params.workflowId || aiBuildStartedFor.current === workflow.id) return;
    const queryToken = new URLSearchParams(window.location.search).get("aiDraft");
    if (!queryToken || !/^[0-9a-f-]{36}$/i.test(queryToken)) return;
    const key = `sturdy:ai-build-draft:${queryToken}`;
    let savedHandoff: string | null = null;
    try { savedHandoff = sessionStorage.getItem(key); } catch { savedHandoff = null; }
    aiBuildStartedFor.current = workflow.id;
    if (!savedHandoff) {
      const currentUrl = new URL(window.location.href);
      currentUrl.searchParams.delete("aiDraft");
      window.history.replaceState(window.history.state, "", `${currentUrl.pathname}${currentUrl.search}${currentUrl.hash}`);
      window.setTimeout(() => {
        if (activeWorkflowId.current !== workflow.id) return;
        setAIBuildState("error");
        setAIBuildMessage("The draft handoff expired or could not be opened. Your workflow is still empty; continue in the editor or start a new draft.");
      }, 0);
      return;
    }
    try {
      const handoff = JSON.parse(savedHandoff) as WorkflowDraftHandoff;
      if (
        handoff.workspace_id !== workflow.workspace_id
        || handoff.disclosure_accepted !== true
        || handoff.result?.state !== "ready"
        || handoff.result.auto_saved !== false
        || handoff.result.auto_executed !== false
        || !handoff.result.definition.nodes.length
        || normalizeWorkflowDefinition(workflow.current_version?.definition).nodes.length > 0
        || normalizeWorkflowDefinition(workflow.current_version?.definition).connections.length > 0
      ) {
        throw new Error("This AI draft could not be verified. Continue building manually.");
      }
      window.setTimeout(() => {
        if (activeWorkflowId.current === workflow.id) void constructWorkflowFromDraft(handoff.result, key, queryToken);
      }, 0);
    } catch (requestError) {
      try { sessionStorage.removeItem(key); } catch { /* browser storage may be unavailable */ }
      window.history.replaceState(window.history.state, "", window.location.pathname);
      const message = requestError instanceof Error ? requestError.message : "This AI draft request could not be verified.";
      window.setTimeout(() => {
        if (activeWorkflowId.current !== workflow.id) return;
        setAIBuildState("error");
        setAIBuildMessage(message);
      }, 0);
    }
  }, [params.workflowId, workflow, constructWorkflowFromDraft]);

  useEffect(() => {
    if (!accessToken || !latestExecutionId) return;
    let active = true;
    let terminal = false;
    let refreshing = false;
    const refresh = async () => {
      if (terminal || refreshing) return;
      refreshing = true;
      try {
        const [execution, steps] = await Promise.all([
          apiRequest<Execution>(`/executions/${latestExecutionId}`, accessToken),
          apiRequest<ExecutionStep[]>(`/executions/${latestExecutionId}/steps`, accessToken),
        ]);
        if (!active) return;
        setExecutionStatus(execution.status);
        setExecutionSteps(steps);
        terminal = ["succeeded", "failed", "cancelled"].includes(execution.status);
      } catch (requestError) {
        if (active) setError(requestError instanceof Error ? requestError.message : "Could not refresh this run.");
        terminal = true;
      } finally {
        refreshing = false;
      }
    };
    void refresh();
    const interval = window.setInterval(() => { void refresh(); }, 2000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [accessToken, latestExecutionId]);

  const trigger = useMemo(() => definition.nodes.find((node) => node.type.startsWith("trigger.")), [definition.nodes]);
  const selectedNode = useMemo(() => definition.nodes.find((node) => node.id === selectedNodeId), [definition.nodes, selectedNodeId]);
  const runnableNodeTypes = useMemo(() => new Set(runnableNodeTypeList), [runnableNodeTypeList]);
  const catalogNodes = useMemo(() => buildWorkflowCatalog(providerCatalog, nodeCapabilities), [providerCatalog, nodeCapabilities]);
  const catalogNodeByType = useMemo(() => new Map(catalogNodes.map((node) => [node.type, node])), [catalogNodes]);
  const providerNodeByType = useMemo(() => new Map(catalogNodes.filter((node) => node.provider && node.type.startsWith("action.")).map((node) => [node.type, node])), [catalogNodes]);
  const nodeCapabilityByType = useMemo(() => new Map(nodeCapabilities.map((capability) => [capability.type, capability])), [nodeCapabilities]);
  const supportedNodeTypes = useMemo(() => new Set([...coreNodeTypes, ...runnableNodeTypes]), [runnableNodeTypes]);
  const validation = useMemo(() => validateDefinition(definition, runnableNodeTypes, supportedNodeTypes, providerNodeByType, nodeCapabilityByType, approvedHttpHosts), [definition, runnableNodeTypes, supportedNodeTypes, providerNodeByType, nodeCapabilityByType, approvedHttpHosts]);
  const selectedAIProvider = selectedNode?.type === "ai.model" ? String(selectedNode.config.provider ?? "") : "";
  const aiProviderStatusLoaded = aiProviderStatusWorkspaceId === workflow?.workspace_id;
  const workspaceAIProviderStatus = useMemo(() => aiProviderStatusLoaded ? aiProviderStatus : [], [aiProviderStatusLoaded, aiProviderStatus]);
  const selectedAIProviderConfigured = workspaceAIProviderStatus.some((status) => status.provider === selectedAIProvider && status.configured);
  const selectedAIModelError = aiModelError?.provider === selectedAIProvider ? aiModelError.message : "";
  const missingAIProviderNodes = useMemo(() => definition.nodes.filter((node) => {
    if (node.type !== "ai.model") return false;
    const provider = String(node.config.provider ?? "");
    return !aiProviderStatusLoaded || !workspaceAIProviderStatus.some((status) => status.provider === provider && status.configured);
  }), [definition.nodes, workspaceAIProviderStatus, aiProviderStatusLoaded]);
  const missingConnectionNodes = useMemo(() => definition.nodes.filter((node) => {
    const descriptor = providerNodeByType.get(node.type);
    return Boolean(descriptor && runnableNodeTypes.has(node.type) && !nodeHasConnection(node, descriptor, connections));
  }), [definition.nodes, providerNodeByType, runnableNodeTypes, connections]);
  const workflowReady = validation.isValid && missingConnectionNodes.length === 0 && missingAIProviderNodes.length === 0;
  const aiBuildInProgress = aiBuildState === "building";
  const nodesById = useMemo(() => new Map(definition.nodes.map((node) => [node.id, node])), [definition.nodes]);
  const deferredSearchQuery = useDeferredValue(searchQuery);
  const visibleCatalog = useMemo(() => catalogNodes.filter((node) =>
    !(pendingAddSourceId && node.category === "Triggers") &&
    matchesNodeSearch(node, deferredSearchQuery),
  ), [catalogNodes, pendingAddSourceId, deferredSearchQuery]);
  const recentlyUsedNodes = useMemo(() => recentNodeTypes.map((type) => catalogNodeByType.get(type)).filter((node): node is WorkflowNodeCatalogItem => Boolean(node)), [recentNodeTypes, catalogNodeByType]);
  const visibleRecentlyUsedNodes = useMemo(() => recentlyUsedNodes.filter((node) =>
    !(pendingAddSourceId && node.category === "Triggers") && matchesNodeSearch(node, deferredSearchQuery),
  ), [recentlyUsedNodes, pendingAddSourceId, deferredSearchQuery]);
  const searchSuggestion = useMemo(() => suggestNodeSearch(deferredSearchQuery, catalogNodes), [catalogNodes, deferredSearchQuery]);
  const hasUnsavedChanges = workflow !== null && (
    workflow.name !== name ||
    JSON.stringify(normalizeWorkflowDefinition(workflow.current_version?.definition)) !== JSON.stringify(definition)
  );
  const selectedDescriptor = selectedNode ? catalogNodeByType.get(selectedNode.type) : undefined;
  const selectedCapability = selectedNode ? nodeCapabilityByType.get(selectedNode.type) : undefined;
  const selectedMappingFields = selectedCapability?.data_mapping_fields ?? [];
  const selectedMappingField = selectedMappingFields.includes(mappingTargetField) ? mappingTargetField : selectedMappingFields[0] ?? "";
  const selectedInputConnections = selectedNode ? definition.connections.filter((connection) => connection.target === selectedNode.id) : [];
  const selectedInputSource = selectedInputConnections.length === 1 ? nodesById.get(selectedInputConnections[0].source) : undefined;
  const selectedInputSourceCapability = selectedInputSource ? nodeCapabilityByType.get(selectedInputSource.type) : undefined;
  const mappingPointerValid = mappingPointer.length <= 256 && JSON_POINTER_PATTERN.test(mappingPointer) && mappingPointer.split("/").length - 1 <= 16;
  const mappingReference = `{{input#${mappingPointer}}}`;
  const selectedProvider = selectedNode ? providerNodeByType.get(selectedNode.type) : undefined;
  const selectedNangoProvider = selectedDescriptor?.provider
    ? providerCatalog.find((provider) => provider.provider === selectedDescriptor.provider)
    : undefined;
  const selectedIntegrationId = (selectedNode ? appSetupByNodeId[selectedNode.id] : undefined) ?? selectedNangoProvider?.integrations[0]?.id ?? "";
  const selectedAvailability = selectedDescriptor && selectedNode
    ? selectedNode.type === "ai.model"
      ? selectedAIProviderConfigured ? "live" : "needs_connection"
      : selectedDescriptor.provider && (selectedDescriptor.connectorOnly || runnableNodeTypes.has(selectedNode.type))
      ? nodeHasConnection(selectedNode, selectedDescriptor, connections) ? "live" : "needs_connection"
      : nodeAvailability(selectedDescriptor, runnableNodeTypes, connections)
    : "coming_soon";
  const selectedProviderConnections = selectedDescriptor?.provider
    ? connections.filter((connection) => connection.provider === selectedDescriptor.provider
      && connection.nango_integration_id)
    : [];
  const runnableProviderNames = [...new Set(catalogNodes.filter((node) => node.type.startsWith("action.") && runnableNodeTypes.has(node.type)).map((node) => node.title.split(" · ")[0]))];

  useEffect(() => {
    if (!accessToken || !workflow?.workspace_id) return;
    let active = true;
    void apiRequest<{ providers: AIProviderStatus[] }>(`/ai/provider-status?workspace_id=${encodeURIComponent(workflow.workspace_id)}`, accessToken)
      .then((result) => {
        if (active) {
          setAIProviderStatus(result.providers);
          setAIProviderStatusError("");
          setAIProviderStatusWorkspaceId(workflow.workspace_id);
        }
      })
      .catch((requestError: unknown) => {
        if (active) {
          setAIProviderStatus([]);
          setAIProviderStatusError(requestError instanceof Error ? requestError.message : "Could not check AI provider setup.");
          setAIProviderStatusWorkspaceId(workflow.workspace_id);
        }
      });
    return () => { active = false; };
  }, [accessToken, workflow?.workspace_id]);

  useEffect(() => {
    if (!accessToken || !workflow?.workspace_id || selectedNode?.type !== "ai.model" || !selectedAIProvider || !aiProviderStatusLoaded || !selectedAIProviderConfigured) return;
    let active = true;
    void apiRequest<{ provider: string; models: AIProviderModel[] }>(
      `/ai/models?workspace_id=${encodeURIComponent(workflow.workspace_id)}&provider=${encodeURIComponent(selectedAIProvider)}`,
      accessToken,
    ).then((result) => {
      if (active) {
        setAIModelOptions((current) => ({ ...current, [selectedAIProvider]: result.models }));
        setAIModelError((current) => current?.provider === selectedAIProvider ? null : current);
      }
    }).catch((requestError: unknown) => {
      if (active) setAIModelError({ provider: selectedAIProvider, message: requestError instanceof Error ? requestError.message : "Could not load models for this provider." });
    });
    return () => { active = false; };
  }, [accessToken, workflow?.workspace_id, selectedNode?.id, selectedNode?.type, selectedAIProvider, selectedAIProviderConfigured, aiProviderStatusLoaded]);

  async function saveWorkflow() {
    if (!accessToken || !workflow || aiBuildInProgress) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      await apiRequest<Workflow>(`/workflows/${workflow.id}`, accessToken, {
        method: "PATCH",
        body: JSON.stringify({ name: name.trim() }),
      });
      await apiRequest(`/workflows/${workflow.id}/versions`, accessToken, {
        method: "POST",
        body: JSON.stringify(definition),
      });
      const [savedWorkflow, history] = await Promise.all([
        apiRequest<Workflow>(`/workflows/${workflow.id}`, accessToken),
        apiRequest<typeof versions>(`/workflows/${workflow.id}/versions`, accessToken),
      ]);
      setWorkflow(savedWorkflow);
      setName(savedWorkflow.name);
      setDefinition(normalizeWorkflowDefinition(savedWorkflow.current_version?.definition ?? definition));
      setNotice("Saved as a new workflow version.");
      setLatestExecutionId(null);
      setExecutionStatus(null);
      setExecutionSteps([]);
      setVersions(history);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save this workflow.");
    } finally {
      setSaving(false);
    }
  }

  async function connectSelectedProvider() {
    const providerKey = selectedDescriptor?.provider;
    const integrationId = selectedIntegrationId;
    const nodeId = selectedNode?.id;
    if (!accessToken || !workflow || !selectedNode || !providerKey || !selectedNangoProvider?.connectable || !canManageConnections || !integrationId || connectingProvider) return;

    setConnectingProvider(providerKey);
    setError("");
    setNotice("");
    setRunConnectionWarning(false);
    connectionCompleted.current = false;
    let activeConnectUI: NangoConnectUI | null = null;
    try {
      const session = await apiRequest<ConnectSessionResponse>("/integrations/connect-session", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workflow.workspace_id, provider: providerKey, integration_id: integrationId }),
      });
      if (!session.token) throw new Error("App authorization couldn’t start. Please try again.");
      activeConnectUI = new ConnectUI({
        sessionToken: session.token,
        onEvent: async (event) => {
          if (event.type === "close") {
            connectUI.current = null;
            setConnectingProvider("");
            if (!connectionCompleted.current) setNotice("Authorization was closed. No account was connected.");
            return;
          }
          if (event.type === "error") {
            setError("App authorization couldn’t finish. Close this window and try connecting again.");
            setConnectingProvider("");
            return;
          }
          if (event.type !== "connect") return;

          connectionCompleted.current = true;
          if (event.payload.providerConfigKey !== integrationId) {
            setError("The selected app returned an unexpected response. No account was connected.");
            setConnectingProvider("");
            activeConnectUI?.close();
            connectUI.current = null;
            return;
          }
          try {
            const connection = await apiRequest<WorkspaceConnection>("/integrations/connections", accessToken, {
              method: "POST",
              body: JSON.stringify({
                workspace_id: workflow.workspace_id,
                provider: providerKey,
                integration_id: integrationId,
                connection_id: event.payload.connectionId,
              }),
            });
            setConnections((current) => [connection, ...current.filter((item) => item.id !== connection.id)]);
            setDefinition((current) => ({
              ...current,
              nodes: current.nodes.map((node) => node.id === nodeId
                ? { ...node, config: { ...node.config, connection_record_id: connection.id } }
                : node),
            }));
            setRunConnectionWarning(false);
            setNotice(`${selectedNangoProvider.display_name} connected for this step.`);
          } catch {
            setError("The app connection couldn’t be verified and saved. Please try again.");
          } finally {
            setConnectingProvider("");
            activeConnectUI?.close();
            connectUI.current = null;
          }
        },
      });
      connectUI.current = activeConnectUI;
      activeConnectUI.open();
    } catch {
      activeConnectUI?.close();
      connectUI.current = null;
      setConnectingProvider("");
      setError("Could not start a secure app connection. Please try again.");
    }
  }

  async function runWorkflow() {
    if (!accessToken || !workflow || aiBuildInProgress || hasUnsavedChanges || !validation.isValid || !workflow.current_version_id) return;
    if (missingAIProviderNodes.length) {
      setError("Add a key for each selected AI provider in Settings before running this workflow.");
      setNotice("");
      return;
    }
    if (missingConnectionNodes.length) {
      setRunConnectionWarning(true);
      setError("");
      setNotice("");
      return;
    }
    setRunConnectionWarning(false);
    setRunning(true);
    setError("");
    setNotice("");
    setLatestExecutionId(null);
    setExecutionStatus("queued");
    setExecutionSteps([]);
    try {
      const execution = await apiRequest<{ id: string; status: string }>(`/workflows/${workflow.id}/execute`, accessToken, {
        method: "POST",
      });
      setLatestExecutionId(execution.id);
      setNotice(`Run ${execution.id.slice(0, 8)} is queued.`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not queue this run.");
    } finally {
      setRunning(false);
    }
  }


  function addNode(type: string, title: string, position?: { x: number; y: number }, sourceNodeId?: string | null) {
    if (aiBuildInProgress) return;
    const descriptor = catalogNodeByType.get(type);
    if (!descriptor || descriptor.connectorOnly || nodeAvailability(descriptor, runnableNodeTypes, connections) === "coming_soon") {
      setNotice("This step isn’t available to add yet. Choose an item marked Live or Needs connection.");
      setAdding(false);
      return;
    }
    if (type === "trigger.manual" && trigger?.type === "trigger.manual") {
      setNotice("This workflow already has a manual trigger.");
      return;
    }
    if (definition.nodes.length >= 100) {
      setError("A workflow can contain at most 100 nodes.");
      return;
    }
    const connectedTargets = new Set(definition.connections.map((connection) => connection.source));
    const previousNode = (sourceNodeId ?? pendingAddSourceId)
      ? definition.nodes.find((node) => node.id === (sourceNodeId ?? pendingAddSourceId))
      : [...definition.nodes].reverse().find((node) => !connectedTargets.has(node.id));
    const x = position?.x ?? (previousNode ? previousNode.position_x + 310 : 140 + definition.nodes.length * 40);
    const y = position?.y ?? (previousNode ? previousNode.position_y : 160 + definition.nodes.length * 72);
    const newNode: WorkflowNode = {
      id: crypto.randomUUID(),
      type,
      config: {
        label: title,
        ...(type === "action.set" ? { value: "" } : {}),
        ...(type === "logic.filter" ? { field: "", operator: "equals", value: "" } : {}),
        ...(type === "data.sort" ? { field: "", direction: "asc" } : {}),
        ...(type === "data.limit" ? { limit: 100 } : {}),
        ...(type === "data.rename_fields" ? { source_field: "", target_field: "" } : {}),
        ...(descriptor?.provider ? { connection_record_id: "" } : {}),
        ...(type === "action.google_sheets.append_row" ? { spreadsheet_id: "", range: "Sheet1!A1", values: [""] } : {}),
        ...(type === "action.google_sheets.read_rows" ? { spreadsheet_id: "", range: "Sheet1!A1:Z100", value_render_option: "FORMATTED_VALUE" } : {}),
        ...(type === "action.slack.send_message" ? { channel: "", text: "" } : {}),
        ...(type === "action.gmail.send_email" ? { to: "", subject: "", body: "" } : {}),
        ...(type === "action.google_calendar.create_event" ? { calendar_id: "primary", summary: "", start: "", end: "", description: "" } : {}),
        ...(type === "action.notion.create_page" ? { parent_page_id: "", title: "", content: "" } : {}),
        ...(type === "action.airtable.create_record" ? { base_id: "", table: "", fields_json: "{}" } : {}),
        ...(type === "action.telegram.send_message" ? { chat_id: "", text: "" } : {}),
        ...(type === "action.discord.send_message" ? { channel_id: "", content: "" } : {}),
        ...(type === "action.stripe.create_customer" ? { email: "", name: "", description: "" } : {}),
        ...(type === "action.stripe.create_payment_link" ? { price_id: "", quantity: 1 } : {}),
        ...(type === "action.supabase.insert_row" ? { table: "", values_json: "{}" } : {}),
        ...(type === "action.supabase.read_rows" ? { table: "", select_columns: "*", limit: 100, filter_column: "", filter_operator: "", filter_value: "" } : {}),
        ...(type === "ai.model" ? { provider: "", model: "", prompt: "", max_tokens: 1024 } : {}),
        ...(type === "action.http" ? { host: approvedHttpHosts[0] ?? "", method: "GET", path: "/", query_params_json: "{}", body_json: "", use_input_as_body: false, accept: "application/json" } : {}),
      },
      position_x: Math.max(24, Math.min(MAX_CANVAS_DIMENSION - nodeWidth - 52, x)),
      position_y: Math.max(24, Math.min(MAX_CANVAS_DIMENSION - nodeHeight - 24, y)),
    };
    const isTrigger = type.startsWith("trigger.");
    setDefinition((current) => ({
      nodes: [...current.nodes, newNode],
      connections: isTrigger || !previousNode
        ? current.connections
        : [...current.connections, { source: previousNode.id, target: newNode.id }],
    }));
    recordNodeUsage(type);
    setSelectedNodeId(newNode.id);
    setConnectionSourceId(null);
    setPendingAddSourceId(null);
    setPanelTab("build");
    setAdding(false);
    setError("");
    setNotice("");
    setRunConnectionWarning(false);
  }

  function updateSelectedNode(key: string, value: unknown) {
    if (!selectedNode || aiBuildInProgress) return;
    const config = { ...selectedNode.config, [key]: value };
    if (selectedNode.type === "logic.filter" && key === "operator") {
      if (value === "exists" || value === "not_exists") delete config.value;
      else if (!("value" in config)) config.value = "";
    }
    setDefinition((current) => ({
      ...current,
      nodes: current.nodes.map((node) => node.id === selectedNode.id
        ? { ...node, config }
        : node),
    }));
    setNotice("");
    setRunConnectionWarning(false);
  }

  function selectNode(nodeId: string) {
    if (connectionSourceId) {
      if (connectionSourceId === nodeId) {
        setNotice("Choose a different node to complete this connection.");
        return;
      }
      const alreadyConnected = definition.connections.some((connection) => connection.source === connectionSourceId && connection.target === nodeId);
      if (alreadyConnected) {
        setNotice("Those nodes are already connected.");
        setConnectionSourceId(null);
        return;
      }
      setDefinition((current) => ({
        ...current,
        connections: [...current.connections, { source: connectionSourceId, target: nodeId }],
      }));
      setNotice("Nodes connected. Save a version to keep this change.");
      setConnectionSourceId(null);
    }
    setSelectedNodeId(nodeId);
  }

  function removeNode(removedId: string) {
    if (aiBuildInProgress || !definition.nodes.some((node) => node.id === removedId)) return;
    setDefinition((current) => ({
      nodes: current.nodes.filter((node) => node.id !== removedId),
      connections: current.connections.filter((connection) => connection.source !== removedId && connection.target !== removedId),
    }));
    setSelectedNodeId((current) => current === removedId ? null : current);
    setAppSetupByNodeId((current) => { const next = { ...current }; delete next[removedId]; return next; });
    setConnectionSourceId((current) => current === removedId ? null : current);
    setPendingAddSourceId((current) => current === removedId ? null : current);
    setRunConnectionWarning(false);
    setNotice("Node removed. Save a version to keep this change.");
  }

  function removeSelectedNode() {
    if (selectedNode) removeNode(selectedNode.id);
  }

  async function deleteCurrentWorkflow() {
    if (!accessToken || !workflow || deletingWorkflow) return;
    setDeletingWorkflow(true);
    setError("");
    try {
      await apiRequest<void>(`/workflows/${workflow.id}`, accessToken, { method: "DELETE" });
      router.push("/workflows");
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not delete this workflow.");
      setDeleteWorkflowOpen(false);
    } finally {
      setDeletingWorkflow(false);
    }
  }

  function moveNode(id: string, x: number, y: number) {
    const nextX = Math.max(24, Math.min(MAX_CANVAS_DIMENSION - nodeWidth - 52, Math.round(x / 10) * 10));
    const nextY = Math.max(24, Math.min(MAX_CANVAS_DIMENSION - nodeHeight - 24, Math.round(y / 10) * 10));
    setDefinition((current) => ({
      ...current,
      nodes: current.nodes.map((node) => node.id === id ? { ...node, position_x: nextX, position_y: nextY } : node),
    }));
  }

  function startMovingNode(event: PointerEvent<HTMLButtonElement>, node: WorkflowNode) {
    if (event.button !== 0 || aiBuildInProgress) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    nodeDrag.current = {
      id: node.id,
      pointerId: event.pointerId,
      clientX: event.clientX,
      clientY: event.clientY,
      x: node.position_x,
      y: node.position_y,
    };
  }

  function moveDraggedNode(event: PointerEvent<HTMLButtonElement>) {
    const drag = nodeDrag.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    moveNode(drag.id, drag.x + event.clientX - drag.clientX, drag.y + event.clientY - drag.clientY);
  }

  function stopMovingNode(event: PointerEvent<HTMLButtonElement>) {
    if (nodeDrag.current?.pointerId === event.pointerId) nodeDrag.current = null;
  }

  function moveNodeWithKeyboard(event: KeyboardEvent<HTMLButtonElement>, node: WorkflowNode) {
    const offsets: Record<string, [number, number]> = {
      ArrowUp: [0, -20],
      ArrowDown: [0, 20],
      ArrowLeft: [-20, 0],
      ArrowRight: [20, 0],
    };
    const offset = offsets[event.key];
    if (!offset) return;
    event.preventDefault();
    moveNode(node.id, node.position_x + offset[0], node.position_y + offset[1]);
  }

  function startDraggingNode(event: DragEvent<HTMLButtonElement>, node: WorkflowNodeCatalogItem) {
    event.dataTransfer.setData("application/x-sturdy-node", node.type);
    event.dataTransfer.setData("text/plain", node.type);
    event.dataTransfer.effectAllowed = "copy";
  }

  function dropNode(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    if (aiBuildInProgress) return;
    const type = event.dataTransfer.getData("application/x-sturdy-node") || event.dataTransfer.getData("text/plain");
    const option = catalogNodeByType.get(type);
    const plane = canvasRef.current;
    const bounds = plane?.getBoundingClientRect();
    if (option && bounds) {
      addNode(option.type, option.title, { x: event.clientX - bounds.left, y: event.clientY - bounds.top }, pendingAddSourceId);
    }
  }

  function allowNodeDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  }

  function openInlineAdd(nodeId: string) {
    setPendingAddSourceId(nodeId);
    setSelectedNodeId(null);
    setPanelTab("build");
    setSearchQuery("");
    setOpenCategories((current) => ({ ...current, "Logic & Control": true, "Data & Transform": true, AI: true, Apps: true }));
    setAdding(true);
    setError("");
  }

  function renderCatalogNode(node: WorkflowNodeCatalogItem) {
    const availability = nodeAvailability(node, runnableNodeTypes, connections);
    const canAdd = !aiBuildInProgress
      && !node.connectorOnly
      && availability !== "coming_soon"
      && !(node.type === "trigger.manual" && trigger?.type === "trigger.manual");
    return <button className={`catalog-item catalog-item-${availability}`} type="button" draggable={canAdd} disabled={!canAdd} onDragStart={(event) => startDraggingNode(event, node)} key={node.type} onClick={() => addNode(node.type, node.title, undefined, pendingAddSourceId)} aria-label={`${node.title}, ${availabilityLabel[availability]}${canAdd ? ", add node" : ", already added"}`}>
      {node.logoUrl ? <ProviderLogo src={node.logoUrl} name={node.title} className="catalog-icon" /> : <span className="catalog-icon" aria-hidden="true">{node.icon}</span>}
      <span className="catalog-copy"><strong>{node.title}</strong><small>{node.description}</small><span className={`catalog-availability availability-${availability}`}>{availabilityLabel[availability]}</span></span>
      <span className={`catalog-add ${canAdd ? "" : "catalog-add-disabled"}`} aria-hidden="true">{canAdd ? "＋" : "✓"}</span>
    </button>;
  }

  if (loading) return <div className="editor-loading" role="status">Opening workflow…</div>;
  if (!workflow) return <section className="editor-unavailable"><Link className="back-link" href="/workflows">← Workflows</Link><div className="empty-glyph" aria-hidden="true">◇</div><h1>We couldn’t open this workflow</h1><p>{error || "The workflow may have been removed or you may not have access to it."}</p><button className="button button-secondary" type="button" onClick={() => { setError(""); setLoading(true); setLoadAttempt((attempt) => attempt + 1); }}>Try again</button></section>;

  const runDisabled = aiBuildInProgress || running || saving || hasUnsavedChanges || !validation.isValid || !workflow.current_version_id;
  const canRunSavedWorkflow = !runDisabled && missingConnectionNodes.length === 0 && missingAIProviderNodes.length === 0;
  const connectionWarning = missingConnectionNodes.length === 1
    ? "1 node needs a connected account before this can run."
    : `${missingConnectionNodes.length} nodes need a connected account before this can run.`;
  const aiProviderWarning = missingAIProviderNodes.length === 1
    ? "1 AI node needs its organization’s provider key configured."
    : `${missingAIProviderNodes.length} AI nodes need their organization’s provider keys configured.`;

  return <div className="editor-page">
    <header className="editor-toolbar">
      <Link className="back-link" href="/workflows"><span aria-hidden="true">←</span> Workflows</Link>
      <div className="editor-title"><input aria-label="Workflow name" value={name} onChange={(event) => setName(event.target.value)} disabled={aiBuildInProgress} /><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></div>
      <div className="editor-actions">
        <button className="button button-secondary button-compact" type="button" onClick={() => { setSelectedNodeId(null); setPendingAddSourceId(null); setPanelTab("build"); setAdding(true); }} disabled={aiBuildInProgress}>＋ Add node</button>
        <button className="button button-secondary button-compact" type="button" onClick={runWorkflow} disabled={!canRunSavedWorkflow} title={hasUnsavedChanges ? "Save your changes before running." : !validation.isValid ? "Fix graph issues before running." : !workflow.current_version_id ? "Save a version before running." : missingConnectionNodes.length ? connectionWarning : missingAIProviderNodes.length ? aiProviderWarning : "Run this saved version."}>{running ? "Queueing…" : "▶ Run saved version"}</button>
        <button className="button button-primary button-compact" type="button" onClick={saveWorkflow} disabled={aiBuildInProgress || saving || !hasUnsavedChanges}>{saving ? "Saving…" : "Save version"}</button>
        {canManageConnections && !aiBuildInProgress && <details className="editor-more-actions"><summary aria-label="More workflow actions">⋯</summary><div role="menu"><button type="button" role="menuitem" onClick={() => setDeleteWorkflowOpen(true)}>Delete workflow</button></div></details>}
      </div>
    </header>
    {(error || notice) && <div className={error ? "inline-alert editor-alert" : "inline-success editor-alert"} role={error ? "alert" : "status"}>{error || notice}{latestExecutionId && <Link href={`/history/${latestExecutionId}`}>View run details <span aria-hidden="true">↗</span></Link>}</div>}
    {aiBuildState !== "idle" && <section className={`ai-canvas-progress ai-progress-${aiBuildState}`} role="status" aria-live="polite">
      <span className="ai-canvas-progress-mark" aria-hidden="true">{aiBuildState === "complete" ? "✓" : aiBuildState === "error" ? "!" : "✳"}</span>
      <div><strong>{aiBuildState === "building" ? "Building on the canvas" : aiBuildState === "complete" ? "Draft ready for review" : "Continue manually"}</strong><span>{aiBuildMessage}</span></div>
      {aiBuildState === "complete" && <button className="button button-primary button-compact" type="button" onClick={saveWorkflow} disabled={saving || !hasUnsavedChanges}>{saving ? "Saving…" : "Save version"}</button>}
      {aiBuildState === "error" && <div className="ai-canvas-error-actions">
        <button className="button button-secondary button-compact" type="button" onClick={() => { setError(""); setAdding(true); setPanelTab("build"); }}>Open node library</button>
      </div>}
      {aiBuildState === "complete" && aiRequiredSetup.length > 0 && <div className="ai-canvas-setup"><strong>Finish app setup after reviewing</strong><ul>{aiRequiredSetup.map((setup) => {
        const node = nodesById.get(setup.node_id);
        return <li key={setup.node_id}><span>{setup.message}</span>{node && <button className="button button-secondary button-compact" type="button" onClick={() => { setSelectedNodeId(node.id); setPanelTab("build"); }}>{`Configure ${nodeLabel(node)}`}</button>}</li>;
      })}</ul><p>To authorize an app, select its node and choose Connect account. Sturdy-v1 will not start sign-in for you; workspace owner or admin access may be required.</p></div>}
    </section>}
    {runConnectionWarning && <section className="run-connection-warning" role="status" aria-label="Workflow connection requirements">
      <div><strong>{connectionWarning}</strong><span>Connect the accounts below, then save a new version before running.</span></div>
      <div className="run-connection-actions">{missingConnectionNodes.map((node) => <button type="button" key={node.id} onClick={() => { setSelectedNodeId(node.id); setPanelTab("build"); setRunConnectionWarning(false); }}>{`Configure ${nodeLabel(node)}`}</button>)}</div>
    </section>}
    {missingAIProviderNodes.length > 0 && <section className="run-connection-warning" role="status" aria-label="AI provider key requirements">
      <div><strong>{aiProviderWarning}</strong><span>Organization owners or admins can add keys in <Link href="/settings#ai-providers">AI provider settings</Link>.</span></div>
      <div className="run-connection-actions">{missingAIProviderNodes.map((node) => <button type="button" key={node.id} onClick={() => { setSelectedNodeId(node.id); setPanelTab("build"); }}>{`Configure ${nodeLabel(node)}`}</button>)}</div>
    </section>}
    <div className={`editor-layout ${aiBuildInProgress ? "is-ai-building" : ""}`} aria-busy={aiBuildInProgress}>
      <section className="canvas-stage" aria-label="Workflow canvas">
        <div className="canvas-toolbar"><div><strong>Workflow canvas</strong><span>Version {workflow.current_version?.version_number ?? versions[0]?.version_number ?? "Draft"}</span></div><button className="canvas-fit-button" type="button" onClick={() => canvasRef.current?.scrollTo({ left: 0, top: 0, behavior: "smooth" })}>Fit canvas</button></div>
        <div className="editor-canvas" onDragEnter={allowNodeDrop} onDragOver={allowNodeDrop} onDrop={dropNode}>
          <div className="canvas-plane" ref={canvasRef} style={{ width: canvasWidth, height: canvasHeight }}>
            <div className="canvas-grid" aria-hidden="true" />
            <svg className="workflow-connections" viewBox={`0 0 ${canvasWidth} ${canvasHeight}`} style={{ width: canvasWidth, height: canvasHeight }} aria-hidden="true">
              <defs><marker id="workflow-arrow" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M0 0 10 5 0 10z" /></marker></defs>
              {definition.connections.map((connection, index) => {
                const source = nodesById.get(connection.source);
                const target = nodesById.get(connection.target);
                if (!source || !target) return null;
                const forward = target.position_x >= source.position_x;
                const direction = forward ? 1 : -1;
                const startX = source.position_x + (forward ? nodeWidth : 0);
                const endX = target.position_x + (forward ? 0 : nodeWidth);
                const startY = source.position_y + nodeHeight / 2;
                const endY = target.position_y + nodeHeight / 2;
                const bend = Math.max(56, Math.abs(endX - startX) * 0.42);
                return <path className="workflow-connection" d={`M ${startX} ${startY} C ${startX + bend * direction} ${startY}, ${endX - bend * direction} ${endY}, ${endX} ${endY}`} markerEnd="url(#workflow-arrow)" key={`${connection.source}-${connection.target}-${index}`} />;
              })}
            </svg>
            {connectionSourceId && <div className="connection-banner" role="status">Choose a node to connect from <strong>{nodeLabel(nodesById.get(connectionSourceId) ?? { id: "", type: "Node", config: {}, position_x: 0, position_y: 0 })}</strong><button type="button" onClick={() => setConnectionSourceId(null)}>Cancel</button></div>}
            {definition.nodes.length ? definition.nodes.map((node) => {
              const label = nodeLabel(node);
              const descriptor = catalogNodeByType.get(node.type);
              const runState = runtimeNodeStatus(executionSteps.find((step) => step.node_id === node.id));
              const isAIModelNode = node.type === "ai.model";
              const isProviderNode = Boolean(descriptor?.provider) || isAIModelNode;
              const isNodeConfigured = isAIModelNode
                ? workspaceAIProviderStatus.some((status) => status.provider === node.config.provider && status.configured)
                : nodeHasConnection(node, descriptor, connections);
              const categoryLabel = descriptor?.category === "Triggers" ? "TRIGGER" : descriptor?.category === "Apps" ? "APP" : descriptor?.category === "AI" ? "AI" : descriptor?.category === "Logic & Control" ? "LOGIC" : "DATA";
              return <article
                className={`editor-node ${node.type === "trigger.manual" ? "editor-node-trigger" : ""} editor-node-run-${runState} ${selectedNodeId === node.id ? "editor-node-selected" : ""} ${connectionSourceId === node.id ? "editor-node-connection-source" : ""} ${connectionSourceId && connectionSourceId !== node.id ? "editor-node-connect-target" : ""} ${aiBuildingNodeId === node.id ? "editor-node-ai-building" : ""}`}
                data-node-id={node.id}
                data-position-x={node.position_x}
                data-position-y={node.position_y}
                key={node.id}
                style={{ left: node.position_x, top: node.position_y }}
                aria-label={`${label}, ${node.type}`}
              >
                <div className="editor-node-heading">
                  {descriptor?.logoUrl
                    ? <ProviderLogo src={descriptor.logoUrl} name={descriptor.title} className={`editor-node-icon ${node.type === "trigger.manual" ? "" : "editor-node-icon-action"}`} />
                    : <span className={`editor-node-icon ${node.type === "trigger.manual" ? "" : "editor-node-icon-action"}`} aria-hidden="true">{descriptor?.icon ?? "◇"}</span>}
                  <span className="editor-node-copy"><small>{categoryLabel}</small><strong>{label}</strong><span>{node.type}</span>{aiBuildingNodeId === node.id && <span className="ai-node-building-label">Building step…</span>}{isProviderNode && <span className={`editor-node-connection-state ${isNodeConfigured ? "is-configured" : "needs-connection"}`}>{isNodeConfigured ? "Configured" : isAIModelNode ? "Needs provider key" : "Needs connection"}</span>}</span>
                  <span className={`editor-node-state editor-node-state-${runState}`} title={`Execution state: ${runState}`}>{runState === "idle" ? "Idle" : runState === "succeeded" ? "Succeeded" : runState === "failed" ? "Failed" : "Running"}</span>
                </div>
                <div className="editor-node-controls">
                  <button className="node-select-button" type="button" aria-pressed={selectedNodeId === node.id} onClick={() => selectNode(node.id)}>{selectedNodeId === node.id ? "Selected" : "Configure"}</button>
                  <button className="node-delete-button" type="button" aria-label={`Delete ${label}`} title="Delete node" disabled={saving || aiBuildInProgress} onClick={() => removeNode(node.id)}>×</button>
                  <button
                    className="node-drag-handle"
                    type="button"
                    aria-label={`Move ${label}; use arrow keys to reposition`}
                    title="Drag to move · Arrow keys to nudge"
                    onPointerDown={(event) => startMovingNode(event, node)}
                    onPointerMove={moveDraggedNode}
                    onPointerUp={stopMovingNode}
                    onPointerCancel={stopMovingNode}
                    onKeyDown={(event) => moveNodeWithKeyboard(event, node)}
                  >⠿</button>
                </div>
                <button className="node-inline-add" type="button" aria-label={`Add a step after ${label}`} title={`Add a step after ${label}`} onClick={() => openInlineAdd(node.id)}>＋</button>
              </article>;
            }) : <div className="canvas-empty"><span className="empty-glyph">◇</span><h2>This workflow has no steps yet</h2><p>Start with a manual trigger, then add an action to shape the result.</p><button className="button button-primary button-compact" type="button" onClick={() => addNode("trigger.manual", "Manual Trigger")}>Add a manual trigger</button></div>}
          </div>
        </div>
        <div className="canvas-footer"><span>{definition.nodes.length} nodes</span><span>{definition.connections.length} connections</span><span className={`canvas-readiness ${workflowReady ? "is-ready" : "needs-work"}`}>{workflowReady ? "Ready to run" : missingAIProviderNodes.length ? "Needs AI provider key" : validation.isValid && missingConnectionNodes.length ? "Needs connection" : `${validation.errors.length} checks need attention`}</span><span className="sandbox-notice">{runnableProviderNames.length ? `${runnableProviderNames.join(" and ")} steps are available.` : "Only steps marked Live can run."}</span></div>
      </section>
      <aside className="builder-panel">
        <div className="builder-tabs" role="tablist" aria-label="Workflow sidebar">
          <button type="button" role="tab" aria-selected={panelTab === "build"} onClick={() => setPanelTab("build")}>Build</button>
          <button type="button" role="tab" aria-selected={panelTab === "history"} onClick={() => setPanelTab("history")}>History</button>
        </div>
        {panelTab === "history" ? <div className="history-tab-content">
          <div className="builder-heading"><div><p className="section-label">Saved changes</p><h2>Version history</h2></div><span className="history-version-count">{versions.length}</span></div>
          <div className="history-version-list">{versions.length ? versions.map((version) => <div className="version-row" key={version.id}><strong>Version {version.version_number}</strong><small>{new Date(version.created_at).toLocaleDateString()}</small></div>) : <p className="muted-copy">Your first save creates a version.</p>}</div>
          <section className={`graph-validation ${workflowReady ? "graph-valid" : "graph-invalid"}`} aria-label="Graph validation">
            <div><span className="validation-mark" aria-hidden="true">{workflowReady ? "✓" : "!"}</span><strong>{workflowReady ? "Ready to run" : validation.isValid && missingConnectionNodes.length ? "Needs connection" : "Check this workflow"}</strong></div>
            {validation.isValid && missingConnectionNodes.length ? <p>{connectionWarning} Save a version after connecting accounts.</p> : validation.isValid ? <p>This workflow is ready to run. Save a version before starting it.</p> : <ul>{validation.errors.map((message) => <li key={message}>{message}</li>)}</ul>}
          </section>
          <section className="history-run-status" aria-label="Latest run status">
            <div className="history-run-heading"><div><p className="section-label">Execution</p><strong>Latest run</strong></div><span className={`status-pill status-${executionStatus ?? "idle"}`}>{executionStatus ?? "Not run yet"}</span></div>
            {latestExecutionId ? <Link className="history-run-link" href={`/workflows/${params.workflowId}/runs/${latestExecutionId}`}>Open run details <span aria-hidden="true">↗</span></Link> : <p className="muted-copy">Run a saved version to see execution details here.</p>}
            {executionSteps.map((step) => {
              const stepNode = step.node_id ? nodesById.get(step.node_id) : undefined;
              return <div className="history-step-row" key={step.id}><span>{stepNode ? nodeLabel(stepNode) : "Execution"}</span><span className={`execution-step-state execution-step-${step.status}`}>{step.status}</span></div>;
            })}
          </section>
        </div> : selectedNode ? <>
          <div className="builder-heading"><div><p className="section-label">Node settings</p><h2>{nodeLabel(selectedNode)}</h2></div><button className="icon-button" type="button" aria-label="Back to node library" onClick={() => setSelectedNodeId(null)}>×</button></div>
          <p className="node-type-caption">{selectedProvider?.title.split(" · ")[0] ?? selectedDescriptor?.category ?? "Workflow node"} <span>·</span> {availabilityLabel[selectedAvailability]}</p>
          <label className="node-field">Step name<input aria-label="Step name" value={nodeLabel(selectedNode)} onChange={(event) => updateSelectedNode("label", event.target.value)} /></label>
          {selectedNode.type === "ai.model" && <>
            <label className="node-field">AI provider<select aria-label="AI provider" value={String(selectedNode.config.provider ?? "")} onChange={(event) => {
              const provider = event.target.value;
              setDefinition((current) => ({
                ...current,
                nodes: current.nodes.map((node) => node.id === selectedNode.id
                  ? { ...node, config: { ...node.config, provider, model: "" } }
                  : node),
              }));
            }}>
              <option value="">Choose a provider</option>
              {AI_PROVIDER_OPTIONS.map((provider) => <option key={provider.provider} value={provider.provider}>{provider.display_name}</option>)}
            </select></label>
            <label className="node-field">Model<select aria-label="AI model" value={String(selectedNode.config.model ?? "")} onChange={(event) => updateSelectedNode("model", event.target.value)} disabled={!selectedAIProviderConfigured || !aiModelOptions[selectedAIProvider]?.length}>
              <option value="">{selectedAIProviderConfigured ? "Choose a model" : "Choose a provider with a saved key"}</option>
              {(aiModelOptions[selectedAIProvider] ?? []).map((model) => <option key={model.id} value={model.id}>{model.name}</option>)}
            </select></label>
            {selectedAIModelError && <p className="billing-inline-error" role="alert">{selectedAIModelError} <Link href="/settings#ai-providers">Manage provider keys</Link></p>}
            {selectedAIProvider && !selectedAIProviderConfigured && <p className="billing-inline-error" role="status">No key is configured for this provider. <Link href="/settings#ai-providers">Manage provider keys</Link></p>}
            {aiProviderStatusError && <p className="billing-inline-error" role="alert">{aiProviderStatusError}</p>}
            <label className="node-field">Prompt<textarea aria-label="AI prompt" maxLength={10000} value={String(selectedNode.config.prompt ?? "")} onChange={(event) => updateSelectedNode("prompt", event.target.value)} placeholder="Describe what the model should do" rows={6} /></label>
            <label className="node-field">Maximum output tokens<input aria-label="Maximum output tokens" type="number" min={1} max={8192} step={1} value={Number(selectedNode.config.max_tokens ?? 1024)} onChange={(event) => updateSelectedNode("max_tokens", Number(event.target.value))} /></label>
            <p className="muted-copy">Uses the organization’s saved provider key. Connected input data is sent to the selected provider as prompt context.</p>
          </>}
          {selectedNode.type === "action.http" && <>
            <label className="node-field">Approved hostname<input aria-label="HTTP approved hostname" list="http-approved-hosts" maxLength={253} value={String(selectedNode.config.host ?? "")} onChange={(event) => updateSelectedNode("host", event.target.value.toLowerCase())} placeholder={approvedHttpHosts[0] ?? "No approved hosts configured"} /><datalist id="http-approved-hosts">{approvedHttpHosts.map((host) => <option key={host} value={host} />)}</datalist></label>
            <label className="node-field">Method<select aria-label="HTTP method" value={String(selectedNode.config.method ?? "GET")} onChange={(event) => updateSelectedNode("method", event.target.value)}><option value="GET">GET</option><option value="POST">POST</option></select></label>
            <label className="node-field">Path<input aria-label="HTTP path" maxLength={2048} value={String(selectedNode.config.path ?? "/")} onChange={(event) => updateSelectedNode("path", event.target.value)} placeholder="/v1/items" /></label>
            <label className="node-field">Query parameters (JSON)<textarea aria-label="HTTP query parameters JSON" maxLength={8000} value={String(selectedNode.config.query_params_json ?? "{}")} onChange={(event) => updateSelectedNode("query_params_json", event.target.value)} placeholder={'{"limit":20}'} rows={3} /></label>
            <label className="node-field">Request body (JSON)<textarea aria-label="HTTP request body JSON" maxLength={20000} value={String(selectedNode.config.body_json ?? "")} onChange={(event) => updateSelectedNode("body_json", event.target.value)} placeholder={'{"status":"ready"}'} rows={5} /></label>
            <label className="node-checkbox"><input type="checkbox" checked={selectedNode.config.use_input_as_body === true} onChange={(event) => updateSelectedNode("use_input_as_body", event.target.checked)} />Use connected step output as body</label>
            <label className="node-field">Expected response format<select aria-label="HTTP response format" value={String(selectedNode.config.accept ?? "application/json")} onChange={(event) => updateSelectedNode("accept", event.target.value)}><option value="application/json">JSON</option><option value="text/plain">Plain text</option></select></label>
            <p className="muted-copy">Only administrator-approved HTTPS hosts work. Redirects, private network targets, arbitrary auth headers, and methods other than GET/POST are blocked.</p>
          </>}
          {selectedNode.type === "action.set" && <label className="node-field">Value to return<textarea aria-label="Value to return" value={String(selectedNode.config.value ?? "")} onChange={(event) => updateSelectedNode("value", event.target.value)} placeholder="Text to pass to the next step" rows={4} /></label>}
          {selectedNode.type === "logic.filter" && <>
            <p className="muted-copy">Input must be a list of records. Text comparisons are case-sensitive.</p>
            <label className="node-field">Field name<input aria-label="Filter field name" value={String(selectedNode.config.field ?? "")} onChange={(event) => updateSelectedNode("field", event.target.value)} placeholder="status" /></label>
            <label className="node-field">Condition<select aria-label="Filter condition" value={String(selectedNode.config.operator ?? "equals")} onChange={(event) => updateSelectedNode("operator", event.target.value)}>
              <option value="equals">Equals</option>
              <option value="not_equals">Does not equal</option>
              <option value="contains">Contains text</option>
              <option value="exists">Field exists</option>
              <option value="not_exists">Field does not exist</option>
            </select></label>
            {["equals", "not_equals", "contains"].includes(String(selectedNode.config.operator ?? "equals")) && <label className="node-field">Value<input aria-label="Filter value" value={String(selectedNode.config.value ?? "")} onChange={(event) => updateSelectedNode("value", event.target.value)} /></label>}
          </>}
          {selectedNode.type === "data.sort" && <>
            <p className="muted-copy">Input must be a list of records. Values in the sort field must share one type.</p>
            <label className="node-field">Field name<input aria-label="Sort field name" value={String(selectedNode.config.field ?? "")} onChange={(event) => updateSelectedNode("field", event.target.value)} placeholder="created_at" /></label>
            <label className="node-field">Order<select aria-label="Sort order" value={String(selectedNode.config.direction ?? "asc")} onChange={(event) => updateSelectedNode("direction", event.target.value)}><option value="asc">Ascending</option><option value="desc">Descending</option></select></label>
          </>}
          {selectedNode.type === "data.limit" && <>
            <p className="muted-copy">Input must be a list. Items after the limit are discarded.</p>
            <label className="node-field">Maximum items<input aria-label="Maximum items" type="number" min="0" max="1000" step="1" value={String(selectedNode.config.limit ?? 100)} onChange={(event) => updateSelectedNode("limit", Number(event.target.value))} /></label>
          </>}
          {selectedNode.type === "data.rename_fields" && <>
            <p className="muted-copy">Input must be an object or a list of objects. Existing target fields are never overwritten.</p>
            <label className="node-field">Current field<input aria-label="Current field name" value={String(selectedNode.config.source_field ?? "")} onChange={(event) => updateSelectedNode("source_field", event.target.value)} /></label>
            <label className="node-field">New field<input aria-label="New field name" value={String(selectedNode.config.target_field ?? "")} onChange={(event) => updateSelectedNode("target_field", event.target.value)} /></label>
          </>}
          {selectedMappingFields.length > 0 && <section className="node-mapping-panel" aria-label="Previous step input mapping">
            <h3>Map previous step data</h3>
            <p>Use one explicit JSON Pointer reference to put data from the directly connected previous step into a supported setting. References resolve only when the workflow runs; arbitrary expressions and code are not supported.</p>
            {selectedInputSource
              ? <><p className="node-mapping-source">Connected source: <strong>{nodeLabel(selectedInputSource)}</strong></p><p className="node-mapping-source">Previous output: {selectedInputSourceCapability?.output_data_description ?? "Output fields depend on the connected provider; do not assume a field path."}</p></>
              : <p className="node-mapping-source">Connect exactly one previous step before applying a mapping.</p>}
            <label className="node-field">Target setting<select aria-label="Mapped target setting" value={selectedMappingField} onChange={(event) => setMappingTargetField(event.target.value)}>
              {selectedMappingFields.map((field) => <option key={field} value={field}>{field}</option>)}
            </select></label>
            <label className="node-field">JSON Pointer path<input aria-label="Mapped JSON Pointer path" maxLength={256} value={mappingPointer} onChange={(event) => setMappingPointer(event.target.value)} placeholder="/email or /items/0/id" /></label>
            <p className="node-mapping-help">Examples: <code>/email</code> or <code>/items/0/id</code>. Leave the path empty to pass the entire JSON value. Use <code>~1</code> for a slash inside a key and <code>~0</code> for a tilde.</p>
            <code className="node-mapping-reference">{mappingReference}</code>
            <button className="button button-secondary button-compact" type="button" onClick={() => { updateSelectedNode(selectedMappingField, mappingReference); setError(""); setNotice(`Mapped ${selectedMappingField} from the connected previous step.`); }} disabled={!selectedInputSource || selectedInputConnections.length !== 1 || !selectedMappingField || !mappingPointerValid}>Use this reference</button>
          </section>}
          {selectedDescriptor?.provider && <section className={`node-app-connect-note ${nodeHasConnection(selectedNode, selectedDescriptor, connections) ? "is-configured" : "needs-connection"}`} aria-label="App connection">
            <div className="node-app-connect-heading"><strong>{nodeHasConnection(selectedNode, selectedDescriptor, connections) ? "Configured" : "Needs connection"}</strong><span>{selectedNangoProvider?.display_name ?? selectedDescriptor.title}</span></div>
            <p>A secure authorization window opens, then you’ll return to this canvas.</p>
            {Boolean(selectedNangoProvider?.integrations.length && selectedNangoProvider.integrations.length > 1) && <label className="node-field">App setup<select aria-label="App setup" value={selectedIntegrationId} onChange={(event) => { if (selectedNode) setAppSetupByNodeId((current) => ({ ...current, [selectedNode.id]: event.target.value })); }}>
              {selectedNangoProvider?.integrations.map((integration) => <option key={integration.id} value={integration.id}>{integration.display_name}</option>)}
            </select></label>}
            {selectedProviderConnections.length > 0 && <label className="node-field">Connected account<select aria-label="Connected account" value={String(selectedNode.config.connection_record_id ?? "")} onChange={(event) => updateSelectedNode("connection_record_id", event.target.value)}>
              <option value="">Select a connected account</option>
              {selectedProviderConnections.map((connection) => <option value={connection.id} key={connection.id}>Connected {new Date(connection.created_at).toLocaleDateString()}</option>)}
            </select></label>}
            {!selectedProviderConnections.length && <p className="node-connection-help">No {selectedNangoProvider?.display_name ?? selectedDescriptor.title} account is connected to this workspace yet.</p>}
            {selectedNangoProvider?.connectable && selectedIntegrationId && <button className="button button-secondary button-compact node-connect-action" type="button" onClick={connectSelectedProvider} disabled={!canManageConnections || connectingProvider === selectedDescriptor.provider}>
              {connectingProvider === selectedDescriptor.provider ? "Opening secure sign-in…" : selectedProviderConnections.length ? "Connect another account" : "Connect account"}
            </button>}
            {!selectedNangoProvider?.connectable && <p className="node-connection-help">This app isn’t available to connect yet.</p>}
            {!canManageConnections && <p className="node-connection-help">Ask a workspace owner or admin to connect accounts.</p>}
            <Link className="node-manage-integrations" href={`/integrations?provider=${encodeURIComponent(selectedDescriptor.provider)}`}>Manage app connections</Link>
          </section>}
          {selectedProvider && <>
            {selectedNode.type === "action.google_sheets.append_row" && <>
              <label className="node-field">Spreadsheet ID<input aria-label="Spreadsheet ID" value={String(selectedNode.config.spreadsheet_id ?? "")} onChange={(event) => updateSelectedNode("spreadsheet_id", event.target.value)} placeholder="Spreadsheet ID from its URL" /></label>
              <label className="node-field">Cell range<input aria-label="Cell range" value={String(selectedNode.config.range ?? "")} onChange={(event) => updateSelectedNode("range", event.target.value)} placeholder="Sheet1!A1" /></label>
              <label className="node-field">Row values<textarea aria-label="Row values" value={Array.isArray(selectedNode.config.values) ? selectedNode.config.values.map((value) => String(value ?? "")).join("\n") : String(selectedNode.config.values ?? "")} onChange={(event) => {
                const nextValue = event.target.value;
                const mapping = inspectInputMappings(nextValue);
                updateSelectedNode("values", mapping.count || mapping.invalid ? nextValue : nextValue.split(/\r?\n/));
              }} placeholder="One cell value per line" rows={4} /></label>
            </>}
            {selectedNode.type === "action.google_sheets.read_rows" && <>
              <label className="node-field">Spreadsheet ID<input aria-label="Spreadsheet ID" value={String(selectedNode.config.spreadsheet_id ?? "")} onChange={(event) => updateSelectedNode("spreadsheet_id", event.target.value)} placeholder="Spreadsheet ID from its URL" /></label>
              <label className="node-field">Cell range<input aria-label="Cell range" value={String(selectedNode.config.range ?? "")} onChange={(event) => updateSelectedNode("range", event.target.value)} placeholder="Sheet1!A1:Z100" /></label>
              <label className="node-field">Value format<select aria-label="Google Sheets value format" value={String(selectedNode.config.value_render_option ?? "FORMATTED_VALUE")} onChange={(event) => updateSelectedNode("value_render_option", event.target.value)}>
                <option value="FORMATTED_VALUE">Formatted values</option>
                <option value="UNFORMATTED_VALUE">Unformatted values</option>
                <option value="FORMULA">Formulas</option>
              </select></label>
            </>}
            {selectedNode.type === "action.slack.send_message" && <>
              <label className="node-field">Slack channel ID<input aria-label="Slack channel ID" value={String(selectedNode.config.channel ?? "")} onChange={(event) => updateSelectedNode("channel", event.target.value)} placeholder="C0123456789" /></label>
              <label className="node-field">Message<textarea aria-label="Slack message" value={String(selectedNode.config.text ?? "")} onChange={(event) => updateSelectedNode("text", event.target.value)} placeholder="Message to post" rows={4} /></label>
            </>}
            {selectedNode.type === "action.gmail.send_email" && <>
              <label className="node-field">Recipient<input aria-label="Email recipient" type="email" maxLength={320} value={String(selectedNode.config.to ?? "")} onChange={(event) => updateSelectedNode("to", event.target.value)} placeholder="person@example.com" /></label>
              <label className="node-field">Subject<input aria-label="Email subject" maxLength={998} value={String(selectedNode.config.subject ?? "")} onChange={(event) => updateSelectedNode("subject", event.target.value)} placeholder="Email subject" /></label>
              <label className="node-field">Message<textarea aria-label="Email message" maxLength={20000} value={String(selectedNode.config.body ?? "")} onChange={(event) => updateSelectedNode("body", event.target.value)} placeholder="Plain-text email message" rows={6} /></label>
            </>}
            {selectedNode.type === "action.google_calendar.create_event" && <>
              <label className="node-field">Calendar ID<input aria-label="Calendar ID" maxLength={320} value={String(selectedNode.config.calendar_id ?? "primary")} onChange={(event) => updateSelectedNode("calendar_id", event.target.value)} placeholder="primary" /></label>
              <label className="node-field">Event title<input aria-label="Event title" maxLength={1024} value={String(selectedNode.config.summary ?? "")} onChange={(event) => updateSelectedNode("summary", event.target.value)} placeholder="Event title" /></label>
              <label className="node-field">Starts<input aria-label="Event start" type={inspectInputMappings(selectedNode.config.start).count ? "text" : "datetime-local"} value={inspectInputMappings(selectedNode.config.start).count ? String(selectedNode.config.start ?? "") : localDateTimeInput(selectedNode.config.start)} onChange={(event) => updateSelectedNode("start", inspectInputMappings(selectedNode.config.start).count ? event.target.value : isoDateTimeValue(event.target.value))} /></label>
              <label className="node-field">Ends<input aria-label="Event end" type={inspectInputMappings(selectedNode.config.end).count ? "text" : "datetime-local"} value={inspectInputMappings(selectedNode.config.end).count ? String(selectedNode.config.end ?? "") : localDateTimeInput(selectedNode.config.end)} onChange={(event) => updateSelectedNode("end", inspectInputMappings(selectedNode.config.end).count ? event.target.value : isoDateTimeValue(event.target.value))} /></label>
              <p className="muted-copy">Times use your browser’s local time and are saved with an explicit time zone.</p>
              <label className="node-field">Description<textarea aria-label="Event description" maxLength={8000} value={String(selectedNode.config.description ?? "")} onChange={(event) => updateSelectedNode("description", event.target.value)} placeholder="Optional event details" rows={4} /></label>
            </>}
            {selectedNode.type === "action.notion.create_page" && <>
              <label className="node-field">Parent page ID<input aria-label="Notion parent page ID" value={String(selectedNode.config.parent_page_id ?? "")} onChange={(event) => updateSelectedNode("parent_page_id", event.target.value)} placeholder="Page ID from the Notion page URL" /></label>
              <label className="node-field">Page title<input aria-label="Notion page title" maxLength={2000} value={String(selectedNode.config.title ?? "")} onChange={(event) => updateSelectedNode("title", event.target.value)} placeholder="New page title" /></label>
              <label className="node-field">Page content<textarea aria-label="Notion page content" maxLength={2000} value={String(selectedNode.config.content ?? "")} onChange={(event) => updateSelectedNode("content", event.target.value)} placeholder="Optional plain-text content" rows={6} /></label>
            </>}
            {selectedNode.type === "action.airtable.create_record" && <>
              <label className="node-field">Base ID<input aria-label="Airtable base ID" maxLength={43} value={String(selectedNode.config.base_id ?? "")} onChange={(event) => updateSelectedNode("base_id", event.target.value)} placeholder="app…" /></label>
              <label className="node-field">Table name or ID<input aria-label="Airtable table" maxLength={200} value={String(selectedNode.config.table ?? "")} onChange={(event) => updateSelectedNode("table", event.target.value)} placeholder="Tasks" /></label>
              <label className="node-field">Record fields (JSON)<textarea aria-label="Airtable record fields JSON" maxLength={20000} value={String(selectedNode.config.fields_json ?? "{}")} onChange={(event) => updateSelectedNode("fields_json", event.target.value)} placeholder={'{"Name":"Example","Status":"New"}'} rows={6} /></label>
              <p className="muted-copy">Use one JSON object with scalar field values; nested objects and arrays are not supported.</p>
            </>}
            {selectedNode.type === "action.telegram.send_message" && <>
              <label className="node-field">Chat ID or channel username<input aria-label="Telegram chat ID" maxLength={100} value={String(selectedNode.config.chat_id ?? "")} onChange={(event) => updateSelectedNode("chat_id", event.target.value)} placeholder="@channelname or numeric chat ID" /></label>
              <label className="node-field">Message<textarea aria-label="Telegram message" maxLength={4096} value={String(selectedNode.config.text ?? "")} onChange={(event) => updateSelectedNode("text", event.target.value)} placeholder="Message to send" rows={4} /></label>
            </>}
            {selectedNode.type === "action.discord.send_message" && <>
              <label className="node-field">Channel ID<input aria-label="Discord channel ID" maxLength={20} value={String(selectedNode.config.channel_id ?? "")} onChange={(event) => updateSelectedNode("channel_id", event.target.value)} placeholder="123456789012345678" /></label>
              <label className="node-field">Message<textarea aria-label="Discord message" maxLength={2000} value={String(selectedNode.config.content ?? "")} onChange={(event) => updateSelectedNode("content", event.target.value)} placeholder="Message to post" rows={4} /></label>
              <p className="muted-copy">Automatic mentions are disabled for this action.</p>
            </>}
            {selectedNode.type === "action.stripe.create_customer" && <>
              <label className="node-field">Customer email<input aria-label="Customer email" type="email" maxLength={320} value={String(selectedNode.config.email ?? "")} onChange={(event) => updateSelectedNode("email", event.target.value)} placeholder="buyer@example.com" /></label>
              <label className="node-field">Name (optional)<input aria-label="Customer name" maxLength={250} value={String(selectedNode.config.name ?? "")} onChange={(event) => updateSelectedNode("name", event.target.value)} placeholder="Customer name" /></label>
              <label className="node-field">Description (optional)<input aria-label="Customer description" maxLength={350} value={String(selectedNode.config.description ?? "")} onChange={(event) => updateSelectedNode("description", event.target.value)} placeholder="Short description" /></label>
            </>}
            {selectedNode.type === "action.stripe.create_payment_link" && <>
              <label className="node-field">Price ID<input aria-label="Stripe price ID" maxLength={100} value={String(selectedNode.config.price_id ?? "")} onChange={(event) => updateSelectedNode("price_id", event.target.value)} placeholder="price_…" /></label>
              <label className="node-field">Quantity<input aria-label="Payment link quantity" type={inspectInputMappings(selectedNode.config.quantity).count ? "text" : "number"} min={1} max={100} step={1} value={String(selectedNode.config.quantity ?? 1)} onChange={(event) => {
                const nextValue = event.target.value;
                updateSelectedNode("quantity", inspectInputMappings(nextValue).count ? nextValue : Number(nextValue));
              }} /></label>
              <p className="muted-copy">This creates a payment link in the connected account; it does not charge a customer.</p>
            </>}
            {selectedNode.type === "action.supabase.insert_row" && <>
              <label className="node-field">Table<input aria-label="Supabase table" maxLength={63} value={String(selectedNode.config.table ?? "")} onChange={(event) => updateSelectedNode("table", event.target.value)} placeholder="work_items" /></label>
              <label className="node-field">Row values (JSON)<textarea aria-label="Supabase row values JSON" maxLength={20000} value={String(selectedNode.config.values_json ?? "{}")} onChange={(event) => updateSelectedNode("values_json", event.target.value)} placeholder={'{"name":"Example","status":"ready"}'} rows={6} /></label>
              <p className="muted-copy">Insert a row into the connected Supabase project using scalar column values.</p>
            </>}
            {selectedNode.type === "action.supabase.read_rows" && <>
              <label className="node-field">Table<input aria-label="Supabase table" maxLength={63} value={String(selectedNode.config.table ?? "")} onChange={(event) => updateSelectedNode("table", event.target.value)} placeholder="work_items" /></label>
              <label className="node-field">Columns<input aria-label="Supabase columns" maxLength={500} value={String(selectedNode.config.select_columns ?? "*")} onChange={(event) => updateSelectedNode("select_columns", event.target.value)} placeholder="id,name,status" /></label>
              <label className="node-field">Maximum rows<input aria-label="Supabase row limit" type="number" min={1} max={500} step={1} value={Number(selectedNode.config.limit ?? 100)} onChange={(event) => updateSelectedNode("limit", Number(event.target.value))} /></label>
              <label className="node-field">Filter column (optional)<input aria-label="Supabase filter column" maxLength={63} value={String(selectedNode.config.filter_column ?? "")} onChange={(event) => updateSelectedNode("filter_column", event.target.value)} placeholder="status" /></label>
              <label className="node-field">Filter operator<select aria-label="Supabase filter operator" value={String(selectedNode.config.filter_operator ?? "")} onChange={(event) => updateSelectedNode("filter_operator", event.target.value)}>
                <option value="">No filter</option><option value="eq">Equals</option><option value="neq">Does not equal</option><option value="gt">Greater than</option><option value="gte">At least</option><option value="lt">Less than</option><option value="lte">At most</option><option value="is">Is true/false/null</option>
              </select></label>
              <label className="node-field">Filter value (optional)<input aria-label="Supabase filter value" maxLength={200} value={String(selectedNode.config.filter_value ?? "")} onChange={(event) => updateSelectedNode("filter_value", event.target.value)} placeholder="ready" /></label>
              <p className="muted-copy">Reads are limited to 500 rows and support simple column filters only.</p>
            </>}
          </>}
          {selectedAvailability === "coming_soon" && <div className="node-not-ready-note"><strong>Not available to use yet</strong><p>This step can be added to a draft, but it can’t run in a workflow yet.</p></div>}
          <div className="node-inspector-actions">
            <button className="button button-secondary button-compact" type="button" onClick={() => { setConnectionSourceId(selectedNode.id); setNotice(""); }}>Connect from this node</button>
            <button className="button button-danger-quiet button-compact" type="button" onClick={removeSelectedNode}>Delete node</button>
          </div>
          <p className="muted-copy">Connected app sign-in details stay private and aren’t included in workflow settings.</p>
        </> : <>
          <div className="builder-heading"><div><p className="section-label">Build</p><h2>Node library</h2></div><span className="runnable-tag">{runnableNodeTypes.size} live</span></div>
          <label className="node-search"><span aria-hidden="true">⌕</span><input aria-label="Search nodes" placeholder="Search nodes" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} /></label>
          {pendingAddSourceId && <div className="inline-add-context" role="status"><span>Adding after <strong>{nodeLabel(nodesById.get(pendingAddSourceId) ?? { id: "", type: "Node", config: {}, position_x: 0, position_y: 0 })}</strong></span><button type="button" onClick={() => setPendingAddSourceId(null)}>Clear</button></div>}
          <Link className="ai-builder-entry" href="/workflows/new/ai"><span aria-hidden="true">✧</span><span><strong>Describe what you want built</strong><small>Ask for a reviewable draft on a dedicated page</small></span><span aria-hidden="true">↗</span></Link>
          <div className="catalog-status-legend" aria-label="Node availability legend">
            <span><i className="catalog-status-dot status-live" />Live</span>
            <span><i className="catalog-status-dot status-needs-connection" />Needs connection</span>
            <span><i className="catalog-status-dot status-coming-soon" />Coming soon</span>
          </div>
          {providerCatalogError && <p className="node-library-message" role="status">The app list isn’t available right now. <Link href="/integrations">Try Integrations</Link>.</p>}
          {!providerCatalogLoaded && !providerCatalogError && <p className="node-library-message" role="status">Loading apps…</p>}
          {searchSuggestion && visibleCatalog.length > 0 && <p className="node-search-suggestion">Showing close matches for <strong>{searchSuggestion}</strong></p>}
          <div className="node-library-list">
            {visibleRecentlyUsedNodes.length > 0 && <section className="node-recent-section" aria-label="Recently used node types"><div className="node-subgroup-heading"><strong>Recently used</strong><span>{visibleRecentlyUsedNodes.length}</span></div><div className="node-category-items">{visibleRecentlyUsedNodes.map(renderCatalogNode)}</div></section>}
            {nodeCategories.map((category) => {
              const categoryNodes = visibleCatalog.filter((node) => node.category === category);
              if (!categoryNodes.length) return null;
              const subgroups = new Map<string, WorkflowNodeCatalogItem[]>();
              categoryNodes.forEach((node) => {
                const subgroup = nodeSubgroup(node);
                subgroups.set(subgroup, [...(subgroups.get(subgroup) ?? []), node]);
              });
              const categoryIcon: Record<NodeCategory, string> = { Triggers: "◷", "Logic & Control": "⑂", "Data & Transform": "◇", AI: "✳", Apps: "⌘" };
              const categoryOpen = Boolean(deferredSearchQuery.trim()) || openCategories[category];
              return <details className="node-category" key={category} open={categoryOpen} onToggle={(event) => {
                const isOpen = event.currentTarget.open;
                setOpenCategories((current) => ({ ...current, [category]: isOpen }));
              }}>
                <summary><span className="node-category-mark" aria-hidden="true">{categoryIcon[category]}</span><strong>{category}</strong><span className="node-category-count">{categoryNodes.length}</span></summary>
                {categoryOpen && <div className="node-category-groups">{[...subgroups].map(([subgroup, groupNodes]) => {
                  const key = `${category}:${subgroup}`;
                  return <details className="node-subcategory" key={key} open={openNodeSubgroups[key] ?? categoryOpen} onToggle={(event) => {
                    const isOpen = event.currentTarget.open;
                    setOpenNodeSubgroups((current) => current[key] === isOpen ? current : { ...current, [key]: isOpen });
                  }}><summary><strong>{subgroup}</strong><span>{groupNodes.length}</span></summary><div className="node-category-items">{groupNodes.map(renderCatalogNode)}</div></details>;
                })}</div>}
              </details>;
            })}
            {providerCatalogLoaded && !catalogNodes.some((node) => node.category === "Apps") && !searchQuery.trim() && <div className="node-library-empty"><strong>No apps are available to add yet.</strong><span>Connect an app in Integrations to see whether it has workflow steps.</span><Link href="/integrations">Browse apps</Link></div>}
            {!visibleCatalog.length && <div className="node-library-empty"><strong>No nodes match “{searchQuery}”.</strong><span>Try a shorter name, app, or action.</span><Link href="/integrations">Browse apps</Link></div>}
          </div>
          <p className="node-library-note">Some apps can be connected today but aren’t usable in a workflow yet. Steps marked Live are ready to add.</p>
          {adding && <div className="builder-hint" role="status">Choose a node or drag it onto the canvas.</div>}
        </>}
        {trigger && <span className="visually-hidden">Trigger node: {nodeLabel(trigger)}</span>}
      </aside>
    </div>
    {deleteWorkflowOpen && <ConfirmDialog
      title="Delete workflow"
      description={`“${workflow.name}” and its saved versions and run history will be permanently deleted. This can’t be undone.`}
      confirmLabel="Delete workflow"
      busyLabel="Deleting…"
      busy={deletingWorkflow}
      onCancel={() => setDeleteWorkflowOpen(false)}
      onConfirm={() => { void deleteCurrentWorkflow(); }}
    />}
  </div>;
}