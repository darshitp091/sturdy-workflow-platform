export type WorkflowNode = {
  id: string;
  type: string;
  config: Record<string, unknown>;
  position_x: number;
  position_y: number;
};

export type WorkflowConnection = {
  source: string;
  target: string;
  source_handle?: string | null;
  target_handle?: string | null;
};

export type WorkflowDefinition = {
  nodes: WorkflowNode[];
  connections: WorkflowConnection[];
};

export function normalizeWorkflowDefinition(definition: WorkflowDefinition | null | undefined): WorkflowDefinition {
  const nodes = definition?.nodes ?? [];
  return {
    nodes: nodes.map((node, index) => ({
      ...node,
      position_x: Number.isFinite(node.position_x) ? node.position_x : 120 + index * 300,
      position_y: Number.isFinite(node.position_y) ? node.position_y : 170,
    })),
    connections: definition?.connections ?? [],
  };
}

export type Workspace = {
  id: string;
  organization_id: string;
  name: string;
};

export type ProviderCatalogEntry = {
  provider: string;
  display_name: string;
  logo_url: string | null;
  categories: string[];
  auth_mode: string;
  integrations: { id: string; display_name: string }[];
  connectable: boolean;
  workflow_ready: boolean;
  registered_operations: { type: string; title: string }[];
  runnable_operations: { type: string; title: string }[];
};

export type Organization = {
  id: string;
  name: string;
  plan: string;
  trial_ends_at: string;
};

export type Workflow = {
  id: string;
  workspace_id: string;
  organization_id: string;
  name: string;
  status: "active" | "inactive";
  current_version_id: string | null;
  created_at: string;
  updated_at: string;
  current_version?: { definition: WorkflowDefinition; version_number: number } | null;
};

export type SturdyAIStatus = {
  assistant_name: string;
  provider: string;
  available: boolean;
  app_catalog_available?: boolean;
  apps?: {
    provider: string;
    display_name: string;
    connectable: boolean;
    connected: boolean;
    registered_operations: { type: string; title: string }[];
    runnable_operations: { type: string; title: string }[];
  }[];
  operations: { type: string; title: string }[];
};

export type WorkflowDraft = {
  name: string;
  summary: string;
  definition: WorkflowDefinition;
  required_setup: string[];
};

export type WorkflowDraftResponse = {
  assistant_name: string;
  message: string;
  drafts: WorkflowDraft[];
  auto_saved: false;
  auto_executed: false;
};

export type Execution = {
  id: string;
  workflow_id: string;
  workflow_version_id?: string;
  status: string;
  started_at: string;
  finished_at: string | null;
};

export type ExecutionStep = {
  id: string;
  execution_id: string;
  node_id: string | null;
  status: string;
  input: unknown;
  output: unknown;
  error: unknown;
  started_at: string | null;
  finished_at: string | null;
  node_key?: string | null;
  node_type?: string | null;
  node_label?: string | null;
  replayable?: boolean;
};

export type SupportAttachment = {
  id: string;
  file_name: string;
  content_type: string;
  file_size: number;
  created_at: string;
};

const apiBaseUrl = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
const internalErrorLanguage = /\b(?:Paddle|AnyRouter|Nango|Supabase|Redis|RQ|Docker|API[_ -]?key|server[- ]side|environment variable|feature flag|egress|worker|not configured|configuration)\b/i;

function safeErrorMessage(detail: unknown, status: number): string {
  if (typeof detail === "string" && detail.trim() && !internalErrorLanguage.test(detail)) return detail;
  if (status === 401 || status === 403) return "Your session may have expired, or your account may not have access to this action.";
  if (status === 404) return "We couldn’t find that item. Refresh the page and try again.";
  if (status === 409) return "This item has changed. Refresh the page and try again.";
  if (status === 413) return "This file or request is too large.";
  if (status === 422) return "Check the information and try again.";
  return "This action isn’t available right now. Please try again shortly.";
}

export async function apiRequest<T>(
  path: string,
  accessToken: string,
  init: RequestInit = {},
): Promise<T> {
  const response = await fetch(`${apiBaseUrl}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
      ...init.headers,
    },
  });

  if (!response.ok) {
    let detail: unknown;
    try {
      const body = (await response.json()) as { detail?: string };
      detail = body.detail;
    } catch {}
    throw new Error(safeErrorMessage(detail, response.status));
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export async function uploadSupportAttachment(
  ticketId: string,
  workspaceId: string,
  accessToken: string,
  file: File,
): Promise<SupportAttachment> {
  const query = new URLSearchParams({ workspace_id: workspaceId, filename: file.name });
  const extension = file.name.split(".").pop()?.toLowerCase();
  const contentType = file.type || ({ pdf: "application/pdf", png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", csv: "text/csv", txt: "text/plain" }[extension ?? ""] ?? "application/octet-stream");
  const response = await fetch(`${apiBaseUrl}/support/tickets/${encodeURIComponent(ticketId)}/attachments?${query}`, {
    method: "POST",
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": contentType,
    },
    body: file,
  });
  if (!response.ok) {
    let detail: unknown;
    try { detail = (await response.json() as { detail?: unknown }).detail; } catch {}
    throw new Error(safeErrorMessage(detail, response.status));
  }
  return await response.json() as SupportAttachment;
}

export async function downloadSupportAttachment(
  ticketId: string,
  attachmentId: string,
  workspaceId: string,
  accessToken: string,
): Promise<Blob> {
  const query = new URLSearchParams({ workspace_id: workspaceId });
  const response = await fetch(`${apiBaseUrl}/support/tickets/${encodeURIComponent(ticketId)}/attachments/${encodeURIComponent(attachmentId)}?${query}`, {
    cache: "no-store",
    headers: { Authorization: `Bearer ${accessToken}` },
  });
  if (!response.ok) {
    let detail: unknown;
    try { detail = (await response.json() as { detail?: unknown }).detail; } catch {}
    throw new Error(safeErrorMessage(detail, response.status));
  }
  return await response.blob();
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}