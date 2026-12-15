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
};

export async function apiRequest<T>(
  path: string,
  accessToken: string,
  init: RequestInit = {},
): Promise<T> {
  const baseUrl = (process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000").replace(/\/$/, "");
  const response = await fetch(`${baseUrl}${path}`, {
    ...init,
    cache: "no-store",
    headers: {
      Authorization: `Bearer ${accessToken}`,
      "Content-Type": "application/json",
      ...init.headers,
    },
  });

  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) message = body.detail;
    } catch {
      // Keep the status message when the server does not return JSON.
    }
    throw new Error(message);
  }

  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  return new Intl.DateTimeFormat("en", { dateStyle: "medium", timeStyle: "short" }).format(new Date(value));
}