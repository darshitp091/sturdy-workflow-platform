import type { WorkflowNodeCapability } from "./api";

export type NodeCategory = "Triggers" | "Logic & Control" | "Data & Transform" | "AI" | "Apps";
export type NodeAvailability = "live" | "needs_connection" | "coming_soon";

export type WorkflowNodeCatalogItem = {
  type: string;
  title: string;
  category: NodeCategory;
  description: string;
  icon: string;
  availability: NodeAvailability;
  provider?: string;
  searchTerms?: string[];
  logoUrl?: string | null;
  connectorOnly?: boolean;
  nangoProviderAvailable?: boolean;
  nangoConnectable?: boolean;
  nangoIntegrationCount?: number;
  authMode?: string;
};

export const nodeCategories: NodeCategory[] = [
  "Triggers",
  "Logic & Control",
  "Data & Transform",
  "AI",
  "Apps",
];

export const workflowNodeCatalog: WorkflowNodeCatalogItem[] = [
  { type: "trigger.manual", title: "Manual Trigger", category: "Triggers", description: "Start a run when you choose to run it.", icon: "◷", availability: "live", searchTerms: ["run by hand", "start"] },
  { type: "trigger.webhook", title: "Webhook", category: "Triggers", description: "Start when an HTTP request reaches a Sturdy endpoint.", icon: "⌁", availability: "coming_soon", searchTerms: ["http call", "request"] },
  { type: "trigger.schedule", title: "Schedule", category: "Triggers", description: "Run on an interval, calendar schedule, or custom cron.", icon: "◷", availability: "coming_soon", searchTerms: ["cron", "daily", "weekly", "calendar"] },
  { type: "trigger.app_event", title: "App Event", category: "Triggers", description: "Start when a connected app has new or changed data.", icon: "↗", availability: "coming_soon", searchTerms: ["polling", "calendar", "new row", "new email"] },
  { type: "trigger.form_submission", title: "Form Submission", category: "Triggers", description: "Start when someone submits a hosted form.", icon: "▤", availability: "coming_soon", searchTerms: ["form"] },

  { type: "logic.if", title: "If", category: "Logic & Control", description: "Choose one of two paths using a condition.", icon: "⑂", availability: "coming_soon", searchTerms: ["condition", "branch"] },
  { type: "logic.switch", title: "Switch", category: "Logic & Control", description: "Route data to a matching case.", icon: "⑃", availability: "coming_soon", searchTerms: ["multi-way", "branch", "case"] },
  { type: "logic.merge", title: "Merge", category: "Logic & Control", description: "Recombine branches by appending or matching a key.", icon: "⤴", availability: "coming_soon", searchTerms: ["append", "matching key"] },
  { type: "logic.filter", title: "Filter", category: "Logic & Control", description: "Keep records that match a field condition.", icon: "▽", availability: "live", searchTerms: ["condition", "drop items", "equals", "contains"] },
  { type: "logic.loop", title: "Loop", category: "Logic & Control", description: "Process a large list in bounded batches.", icon: "↻", availability: "coming_soon", searchTerms: ["batch", "stream", "large dataset"] },
  { type: "logic.wait", title: "Wait / Delay", category: "Logic & Control", description: "Pause for a duration, a time, or an external response.", icon: "Ⅱ", availability: "coming_soon", searchTerms: ["pause", "delay"] },
  { type: "logic.approval", title: "Hold for Approval", category: "Logic & Control", description: "Pause until a named person approves or rejects.", icon: "✓", availability: "coming_soon", searchTerms: ["human review", "approve", "reject"] },
  { type: "logic.stop_error", title: "Stop and Error", category: "Logic & Control", description: "Stop this run with a message you choose.", icon: "!", availability: "coming_soon", searchTerms: ["fail", "error"] },
  { type: "logic.aggregate", title: "Aggregate", category: "Logic & Control", description: "Combine many items into one summary item.", icon: "∑", availability: "coming_soon", searchTerms: ["combine", "summarize"] },

  { type: "action.set", title: "Edit Fields", category: "Data & Transform", description: "Emit one fixed literal value to the next step.", icon: "◇", availability: "live", searchTerms: ["set a value", "fixed value", "literal"] },
  { type: "transform.code", title: "Code", category: "Data & Transform", description: "Transform data in a restricted JavaScript or Python sandbox.", icon: "{ }", availability: "coming_soon", searchTerms: ["javascript", "python", "script"] },
  { type: "action.http", title: "HTTP Request", category: "Data & Transform", description: "Call an approved external service through guarded egress.", icon: "↗", availability: "coming_soon", searchTerms: ["api", "request", "http"] },
  { type: "data.extract_file", title: "Extract from File", category: "Data & Transform", description: "Read structured content from an uploaded file.", icon: "⇧", availability: "coming_soon", searchTerms: ["file", "document"] },
  { type: "data.parse_html", title: "Parse HTML", category: "Data & Transform", description: "Select useful fields from an HTML document.", icon: "<> ", availability: "coming_soon", searchTerms: ["extract", "web page"] },
  { type: "data.parse_markdown", title: "Parse Markdown", category: "Data & Transform", description: "Extract headings, links, and text from Markdown.", icon: "M↓", availability: "coming_soon", searchTerms: ["extract"] },
  { type: "data.parse_xml", title: "Parse XML", category: "Data & Transform", description: "Turn XML into structured fields.", icon: "⌘", availability: "coming_soon", searchTerms: ["extract"] },
  { type: "data.sort", title: "Sort", category: "Data & Transform", description: "Order records by one field; missing values stay last.", icon: "↕", availability: "live", searchTerms: ["order", "ascending", "descending"] },
  { type: "data.limit", title: "Limit", category: "Data & Transform", description: "Keep up to 1,000 items from the start of a list.", icon: "#", availability: "live", searchTerms: ["maximum", "count", "take"] },
  { type: "data.rename_fields", title: "Rename Field", category: "Data & Transform", description: "Rename one field without overwriting existing data.", icon: "↔", availability: "live", searchTerms: ["map fields", "key"] },
  { type: "data.split_out", title: "Split Out", category: "Data & Transform", description: "Turn a list into individual items.", icon: "⊞", availability: "coming_soon", searchTerms: ["list", "items"] },

  { type: "ai.model", title: "AI · Generate a completion", category: "AI", description: "Use an organization-owned provider key to generate text from a prompt and connected input.", icon: "✳", availability: "live", searchTerms: ["openai", "anthropic", "openrouter", "mistral", "glm", "deepseek", "bring your own key"] },
  { type: "ai.agent", title: "AI Agent", category: "AI", description: "Reason across approved workflow tools with bounded steps.", icon: "✧", availability: "coming_soon", searchTerms: ["tools", "reasoning"] },
  { type: "ai.memory", title: "Memory", category: "AI", description: "Keep approved context for an AI Agent conversation.", icon: "▤", availability: "coming_soon", searchTerms: ["conversation", "context"] },

  { type: "action.gmail.send_email", title: "Gmail · Send email", category: "Apps", description: "Send a plain-text email through a connected mailbox.", icon: "✉", availability: "coming_soon", provider: "google-mail", searchTerms: ["gmail", "email", "send"] },
  { type: "action.google_sheets.append_row", title: "Google Sheets · Append a row", category: "Apps", description: "Add a row to a connected spreadsheet.", icon: "▦", availability: "coming_soon", provider: "google-sheet", searchTerms: ["sheets", "spreadsheet"] },
  { type: "action.google_sheets.read_rows", title: "Google Sheets · Read rows", category: "Apps", description: "Read values from a bounded spreadsheet range.", icon: "▦", availability: "coming_soon", provider: "google-sheet", searchTerms: ["sheets", "spreadsheet", "read", "rows"] },
  { type: "action.slack.send_message", title: "Slack · Send a message", category: "Apps", description: "Post a message to a connected channel.", icon: "▤", availability: "coming_soon", provider: "slack", searchTerms: ["chat", "message"] },
  { type: "action.google_calendar.create_event", title: "Google Calendar · Create an event", category: "Apps", description: "Create an event on a connected calendar.", icon: "◷", availability: "coming_soon", provider: "google-calendar", searchTerms: ["calendar", "event", "schedule"] },
  { type: "action.notion.create_page", title: "Notion · Create a page", category: "Apps", description: "Create a page under a connected parent page.", icon: "▣", availability: "coming_soon", provider: "notion", searchTerms: ["notion", "document", "page"] },
  { type: "action.airtable.create_record", title: "Airtable · Create a record", category: "Apps", description: "Create a record with bounded scalar fields.", icon: "▤", availability: "coming_soon", provider: "airtable", searchTerms: ["airtable", "table", "record"] },
  { type: "action.telegram.send_message", title: "Telegram · Send a message", category: "Apps", description: "Send a plain-text message through a connected bot.", icon: "➤", availability: "coming_soon", provider: "telegram", searchTerms: ["telegram", "chat", "message"] },
  { type: "action.discord.send_message", title: "Discord · Send a channel message", category: "Apps", description: "Post a plain-text message without triggering mentions.", icon: "◉", availability: "coming_soon", provider: "discord", searchTerms: ["discord", "channel", "message"] },
  { type: "action.stripe.create_customer", title: "Stripe · Create a customer", category: "Apps", description: "Create a customer in the connected account.", icon: "$", availability: "coming_soon", provider: "stripe", searchTerms: ["stripe", "customer", "payments"] },
  { type: "action.stripe.create_payment_link", title: "Stripe · Create a payment link", category: "Apps", description: "Create a payment link for one existing price.", icon: "$", availability: "coming_soon", provider: "stripe", searchTerms: ["stripe", "payment", "link"] },
  { type: "action.supabase.insert_row", title: "Supabase · Insert a row", category: "Apps", description: "Insert a row with scalar values into a connected project.", icon: "▦", availability: "coming_soon", provider: "supabase", searchTerms: ["supabase", "database", "insert", "row"] },
  { type: "action.supabase.read_rows", title: "Supabase · Read rows", category: "Apps", description: "Read a bounded set of rows with simple column filters.", icon: "▦", availability: "coming_soon", provider: "supabase", searchTerms: ["supabase", "database", "read", "query"] },
];

export function applyNodeCapabilities(
  items: WorkflowNodeCatalogItem[],
  capabilities: WorkflowNodeCapability[],
): WorkflowNodeCatalogItem[] {
  const capabilityByType = new Map(capabilities.map((capability) => [capability.type, capability]));
  return items.map((item) => {
    const capability = capabilityByType.get(item.type);
    return capability && !item.connectorOnly
      ? { ...item, availability: capability.availability }
      : item;
  });
}

function editDistance(left: string, right: string): number {
  if (left === right) return 0;
  if (!left.length) return right.length;
  if (!right.length) return left.length;
  let previous = Array.from({ length: right.length + 1 }, (_, index) => index);
  for (let leftIndex = 1; leftIndex <= left.length; leftIndex += 1) {
    const current = [leftIndex];
    for (let rightIndex = 1; rightIndex <= right.length; rightIndex += 1) {
      current[rightIndex] = Math.min(
        current[rightIndex - 1] + 1,
        previous[rightIndex] + 1,
        previous[rightIndex - 1] + (left[leftIndex - 1] === right[rightIndex - 1] ? 0 : 1),
      );
    }
    previous = current;
  }
  return previous[right.length];
}

function searchTerms(item: WorkflowNodeCatalogItem): string[] {
  return [item.title, item.type, ...(item.searchTerms ?? [])]
    .join(" ")
    .toLowerCase()
    .split(/[^a-z0-9]+/)
    .filter(Boolean);
}

export function matchesNodeSearch(item: WorkflowNodeCatalogItem, query: string): boolean {
  const normalizedQuery = query.trim().toLowerCase();
  if (!normalizedQuery) return true;
  const text = `${item.title} ${item.description} ${item.category} ${item.type} ${(item.searchTerms ?? []).join(" ")}`.toLowerCase();
  if (text.includes(normalizedQuery)) return true;
  const allowedDistance = normalizedQuery.length >= 7 ? 2 : 1;
  return searchTerms(item).some((term) => term.length >= 4 && normalizedQuery.length >= 4 && Math.abs(term.length - normalizedQuery.length) <= allowedDistance && editDistance(normalizedQuery, term) <= allowedDistance);
}

export function suggestNodeSearch(query: string, items: WorkflowNodeCatalogItem[]): string | null {
  const normalizedQuery = query.trim().toLowerCase();
  if (normalizedQuery.length < 4) return null;
  let suggestion: { term: string; distance: number } | null = null;
  for (const item of items) {
    for (const term of searchTerms(item)) {
      if (term === normalizedQuery || term.includes(normalizedQuery) || normalizedQuery.includes(term)) continue;
      const distance = editDistance(normalizedQuery, term);
      if (distance <= (normalizedQuery.length >= 7 ? 2 : 1) && (!suggestion || distance < suggestion.distance)) {
        suggestion = { term, distance };
      }
    }
  }
  if (!suggestion) return null;
  return suggestion.term.charAt(0).toUpperCase() + suggestion.term.slice(1);
}