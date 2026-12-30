"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { ProviderLogo } from "@/components/provider-logo";
import { apiRequest, formatDate, type Execution, type Organization, type ProviderCatalogEntry, type Workflow, type WorkflowDefinition, type Workspace } from "@/lib/api";

type WorkspaceConnection = { id: string; provider: string; created_at: string };
type ConnectionsResponse = { connections: WorkspaceConnection[]; can_manage: boolean };
type ActivityMember = { user_id: string; email: string | null; role: string; created_at: string };
type ActivityEvent = { id: string; label: string; detail: string; timestamp: string; href: string; kind: "workflow" | "run" | "connection" | "member" };
type ExecutionMetrics = { current_runs: number; previous_runs: number; current_succeeded: number; current_failed: number; previous_succeeded: number; previous_failed: number };

const starterTemplates = [
  { id: "lead-sheet", title: "Lead details to a sheet", category: "Sales operations", summary: "Shape lead fields, then prepare a row for Google Sheets.", steps: ["Manual Trigger", "Edit Fields", "Append row · Google Sheets"], note: "Connect Sheets and fill in the spreadsheet; provider execution is still in preview." },
  { id: "form-slack", title: "Form response to Slack", category: "Team handoff", summary: "Preview a form-to-channel handoff and configure the Slack action.", steps: ["Form Submission · preview", "Send message · Slack"], note: "Form triggers and provider execution are preview-only; this draft starts manually." },
  { id: "scheduled-report", title: "Scheduled report starter", category: "Reporting", summary: "Shape report content now and add a schedule when it is available.", steps: ["Schedule · preview", "Edit Fields"], note: "Schedule is preview-only; this draft starts with Manual Trigger." },
] as const;

function templateDefinition(templateId: string): WorkflowDefinition {
  const ids = [crypto.randomUUID(), crypto.randomUUID(), crypto.randomUUID()];
  if (templateId === "form-slack") return {
    nodes: [
      { id: ids[0], type: "trigger.manual", config: { label: "When I run this" }, position_x: 120, position_y: 150 },
      { id: ids[1], type: "action.slack.send_message", config: { label: "Send a message", connection_record_id: "", channel: "", text: "A new form response was received." }, position_x: 440, position_y: 150 },
    ],
    connections: [{ source: ids[0], target: ids[1] }],
  };
  if (templateId === "scheduled-report") return {
    nodes: [
      { id: ids[0], type: "trigger.manual", config: { label: "When I run this" }, position_x: 120, position_y: 150 },
      { id: ids[1], type: "action.set", config: { label: "Edit Fields", value: "Report summary" }, position_x: 440, position_y: 150 },
    ],
    connections: [{ source: ids[0], target: ids[1] }],
  };
  return {
    nodes: [
      { id: ids[0], type: "trigger.manual", config: { label: "When I run this" }, position_x: 120, position_y: 150 },
      { id: ids[1], type: "action.set", config: { label: "Edit Fields", value: "Lead name, email, and company" }, position_x: 440, position_y: 150 },
      { id: ids[2], type: "action.google_sheets.append_row", config: { label: "Append a row", connection_record_id: "", spreadsheet_id: "", range: "Leads!A:C", values: ["", "", ""] }, position_x: 760, position_y: 150 },
    ],
    connections: [{ source: ids[0], target: ids[1] }, { source: ids[1], target: ids[2] }],
  };
}

export default function DashboardPage() {
  const { accessToken } = useAuth();
  const router = useRouter();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [providers, setProviders] = useState<ProviderCatalogEntry[]>([]);
  const [connections, setConnections] = useState<WorkspaceConnection[]>([]);
  const [members, setMembers] = useState<ActivityMember[]>([]);
  const [executionMetrics, setExecutionMetrics] = useState<ExecutionMetrics | null>(null);
  const [providerCatalogError, setProviderCatalogError] = useState(false);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [creatingTemplate, setCreatingTemplate] = useState("");
  const [referenceTime, setReferenceTime] = useState(0);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    Promise.all([
      apiRequest<Workspace[]>("/workspaces", accessToken),
      apiRequest<Organization[]>("/organizations", accessToken),
      apiRequest<Workflow[]>("/workflows", accessToken),
      apiRequest<Execution[]>("/executions?limit=100", accessToken),
    ]).then(([nextWorkspaces, nextOrganizations, nextWorkflows, nextExecutions]) => {
      if (!active) return;
      setWorkspaces(nextWorkspaces);
      setOrganizations(nextOrganizations);
      setWorkflows(nextWorkflows);
      setExecutions(nextExecutions);
      const loadedAt = Date.now();
      setReferenceTime(loadedAt);
      if (nextOrganizations.length) {
        const currentStart = new Date(loadedAt - 7 * 24 * 60 * 60 * 1000).toISOString();
        const previousStart = new Date(loadedAt - 14 * 24 * 60 * 60 * 1000).toISOString();
        void Promise.all(nextOrganizations.map((organization) => apiRequest<ExecutionMetrics>(`/dashboard/execution-metrics?organization_id=${encodeURIComponent(organization.id)}&current_start=${encodeURIComponent(currentStart)}&previous_start=${encodeURIComponent(previousStart)}`, accessToken)))
          .then((metricsByOrganization) => {
            if (!active) return;
            setExecutionMetrics(metricsByOrganization.reduce<ExecutionMetrics>((total, metrics) => ({
              current_runs: total.current_runs + metrics.current_runs,
              previous_runs: total.previous_runs + metrics.previous_runs,
              current_succeeded: total.current_succeeded + metrics.current_succeeded,
              current_failed: total.current_failed + metrics.current_failed,
              previous_succeeded: total.previous_succeeded + metrics.previous_succeeded,
              previous_failed: total.previous_failed + metrics.previous_failed,
            }), { current_runs: 0, previous_runs: 0, current_succeeded: 0, current_failed: 0, previous_succeeded: 0, previous_failed: 0 }));
          })
          .catch(() => { if (active) setExecutionMetrics(null); });
      }
    }).catch((requestError: unknown) => {
      if (active) setError(requestError instanceof Error ? requestError.message : "Could not load workspace data.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [accessToken]);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    apiRequest<ProviderCatalogEntry[]>("/integrations/catalog", accessToken).then((catalog) => {
      if (active) {
        setProviders(catalog.filter((provider) => provider.connectable));
        setProviderCatalogError(false);
      }
    }).catch(() => {
      if (active) setProviderCatalogError(true);
    });
    return () => { active = false; };
  }, [accessToken]);

  useEffect(() => {
    if (!accessToken || !workspaces.length) return;
    let active = true;
    Promise.allSettled(workspaces.map((workspace) => apiRequest<ConnectionsResponse>(`/integrations/connections?workspace_id=${encodeURIComponent(workspace.id)}`, accessToken)))
      .then((results) => {
        if (!active) return;
        const uniqueConnections = new Map(results.flatMap((result) => result.status === "fulfilled" ? result.value.connections : []).map((connection) => [connection.id, connection]));
        setConnections([...uniqueConnections.values()]);
      });
    return () => { active = false; };
  }, [accessToken, workspaces]);

  useEffect(() => {
    if (!accessToken || !organizations.length) return;
    let active = true;
    Promise.allSettled(organizations.map((organization) => apiRequest<{ members: ActivityMember[] }>(`/organizations/${encodeURIComponent(organization.id)}/members`, accessToken)))
      .then((results) => { if (active) setMembers(results.flatMap((result) => result.status === "fulfilled" ? result.value.members : [])); });
    return () => { active = false; };
  }, [accessToken, organizations]);

  async function createWorkflow() {
    if (!accessToken || !workspaces[0]) return;
    setCreating(true);
    setError("");
    const triggerId = crypto.randomUUID();
    const actionId = crypto.randomUUID();
    try {
      const workflow = await apiRequest<Workflow>("/workflows", accessToken, {
        method: "POST",
        body: JSON.stringify({
          workspace_id: workspaces[0].id,
          name: "Untitled workflow",
          definition: {
            nodes: [
              { id: triggerId, type: "trigger.manual", config: { label: "When I run this" }, position_x: 120, position_y: 120 },
              { id: actionId, type: "action.set", config: { label: "Set a value", value: "Hello from Sturdy" }, position_x: 440, position_y: 120 },
            ],
            connections: [{ source: triggerId, target: actionId }],
          },
        }),
      });
      router.push(`/workflows/${workflow.id}`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not create the workflow.");
      setCreating(false);
    }
  }

  async function createWorkflowFromTemplate(templateId: string) {
    if (!accessToken || !workspaces[0] || creatingTemplate) return;
    const template = starterTemplates.find((item) => item.id === templateId);
    if (!template) return;
    setCreatingTemplate(templateId);
    setError("");
    try {
      const workflow = await apiRequest<Workflow>("/workflows", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspaces[0].id, name: template.title, definition: templateDefinition(templateId) }),
      });
      router.push(`/workflows/${workflow.id}`);
    } catch (requestError: unknown) {
      setError(requestError instanceof Error ? requestError.message : "Could not create this starter workflow.");
      setCreatingTemplate("");
    }
  }

  const activeWorkflows = workflows.filter((workflow) => workflow.status === "active").length;
  const organization = organizations[0];
  const priorityApps = ["slack", "google-mail", "google-sheets", "openai", "notion", "airtable", "stripe", "postgres"];
  const orderedProviders = [...providers].sort((left, right) => {
    const priority = (provider: ProviderCatalogEntry) => {
      const key = `${provider.provider} ${provider.display_name}`.toLowerCase().replaceAll(" ", "-");
      const index = priorityApps.findIndex((app) => key.includes(app));
      return index < 0 ? priorityApps.length : index;
    };
    return priority(left) - priority(right) || left.display_name.localeCompare(right.display_name);
  });
  const now = referenceTime;
  const week = 7 * 24 * 60 * 60 * 1000;
  const within = (value: string | null | undefined, start: number, end: number) => {
    const time = value ? new Date(value).getTime() : Number.NaN;
    return Number.isFinite(time) && time >= start && time < end;
  };
  const thisWeekWorkflows = workflows.filter((workflow) => within(workflow.created_at, now - week, now)).length;
  const lastWeekWorkflows = workflows.filter((workflow) => within(workflow.created_at, now - week * 2, now - week)).length;
  const currentRunCount = executionMetrics?.current_runs ?? 0;
  const previousRunCount = executionMetrics?.previous_runs ?? 0;
  const completedThisWeek = (executionMetrics?.current_succeeded ?? 0) + (executionMetrics?.current_failed ?? 0);
  const completedLastWeek = (executionMetrics?.previous_succeeded ?? 0) + (executionMetrics?.previous_failed ?? 0);
  const successRate = completedThisWeek ? Math.round((executionMetrics?.current_succeeded ?? 0) / completedThisWeek * 100) : null;
  const previousSuccessRate = completedLastWeek ? Math.round((executionMetrics?.previous_succeeded ?? 0) / completedLastWeek * 100) : null;
  const workflowDelta = thisWeekWorkflows - lastWeekWorkflows;
  const runDelta = currentRunCount - previousRunCount;
  const successDelta = successRate !== null && previousSuccessRate !== null ? successRate - previousSuccessRate : null;
  const connectedAppCount = new Set(connections.map((connection) => connection.provider)).size;
  const workflowNames = useMemo(() => new Map(workflows.map((workflow) => [workflow.id, workflow.name])), [workflows]);
  const providerNames = useMemo(() => new Map(providers.map((provider) => [provider.provider, provider.display_name])), [providers]);
  const activity = useMemo(() => {
    const events: ActivityEvent[] = [
      ...workflows.map((workflow) => ({
        id: `workflow:${workflow.id}`,
        label: "Workflow created",
        detail: workflow.name,
        timestamp: workflow.created_at,
        href: `/workflows/${workflow.id}`,
        kind: "workflow" as const,
      })),
      ...executions.map((execution) => ({
        id: `run:${execution.id}`,
        label: execution.status === "succeeded" ? "Run succeeded" : execution.status === "failed" ? "Run failed" : "Run started",
        detail: workflowNames.get(execution.workflow_id) ?? "Workflow run",
        timestamp: execution.finished_at ?? execution.started_at,
        href: `/workflows/${execution.workflow_id}/runs/${execution.id}`,
        kind: "run" as const,
      })),
      ...connections.map((connection) => ({
        id: `connection:${connection.id}`,
        label: "App connected",
        detail: providerNames.get(connection.provider) ?? connection.provider,
        timestamp: connection.created_at,
        href: `/integrations?provider=${encodeURIComponent(connection.provider)}`,
        kind: "connection" as const,
      })),
      ...members.map((member) => ({
        id: `member:${member.user_id}:${member.created_at}`,
        label: "Team member joined",
        detail: member.email || `${member.role} member`,
        timestamp: member.created_at,
        href: "/settings#team",
        kind: "member" as const,
      })),
    ];
    return events.filter((event) => Number.isFinite(new Date(event.timestamp).getTime()))
      .sort((left, right) => new Date(right.timestamp).getTime() - new Date(left.timestamp).getTime())
      .slice(0, 12);
  }, [workflows, executions, connections, members, workflowNames, providerNames]);
  return (
    <div className="page-stack dashboard-page">
      <section className="page-heading-row dashboard-heading">
        <div><p className="section-label">{organization?.name ?? "Your workspace"}</p><h1>Your automations, at a glance.</h1><p>See what changed, what ran, and where to build next.</p></div>
        <div className="dashboard-primary-actions"><button className="button button-secondary" type="button" onClick={createWorkflow} disabled={creating || !workspaces.length}>{creating ? "Creating…" : "+ New workflow"}</button><Link className="button button-primary" href="/workflows/new/ai">✳ Build with AI</Link></div>
      </section>
      {error && <div className="inline-alert" role="alert"><strong>Workspace data could not load.</strong><span>{error}</span><button type="button" onClick={() => window.location.reload()}>Retry</button></div>}
      {loading ? <div className="loading-line">Loading your workspace activity…</div> : <>
        {!workspaces.length && <div className="inline-alert" role="status"><strong>No workspace is available for this account.</strong><span>Refresh the page or ask your organization owner for access.</span></div>}
        <section className="dashboard-stat-grid" aria-label="Workspace trends">
          <article className="workspace-stat-card dashboard-stat"><div><span>Workflows</span><span className="dashboard-stat-icon">◇</span></div><strong>{workflows.length}</strong><small>{activeWorkflows} active</small><span className={`dashboard-trend ${workflowDelta < 0 ? "is-down" : ""}`}>{workflowDelta > 0 ? `↑ +${workflowDelta} this week` : workflowDelta < 0 ? `↓ ${workflowDelta} this week` : "— No change this week"}</span></article>
          <article className="workspace-stat-card dashboard-stat"><div><span>Runs this week</span><span className="dashboard-stat-icon">↻</span></div><strong>{executionMetrics ? currentRunCount : "—"}</strong><small>Complete organization-wide count</small><span className={`dashboard-trend ${runDelta < 0 ? "is-down" : ""}`}>{!executionMetrics ? "Trend data unavailable" : runDelta > 0 ? `↑ +${runDelta} vs last week` : runDelta < 0 ? `↓ ${Math.abs(runDelta)} vs last week` : "— Steady vs last week"}</span></article>
          <article className="workspace-stat-card dashboard-stat"><div><span>Success rate</span><span className="dashboard-stat-icon">✓</span></div><strong>{successRate === null ? "—" : `${successRate}%`}</strong><small>{completedThisWeek} completed this week</small><span className={`dashboard-trend ${successDelta !== null && successDelta < 0 ? "is-down" : ""}`}>{successDelta === null ? "No previous week to compare" : successDelta > 0 ? `↑ +${successDelta} pts vs last week` : successDelta < 0 ? `↓ ${Math.abs(successDelta)} pts vs last week` : "— Same as last week"}</span></article>
          <article className="workspace-stat-card dashboard-stat dashboard-stat-connected"><div><span>Connected apps</span><span className="dashboard-stat-icon">⌁</span></div><strong>{connectedAppCount}</strong><small>{connections.length === 1 ? "1 connected account" : `${connections.length} connected accounts`}</small><Link href="/integrations">Manage connections</Link></article>
        </section>
        <div className="dashboard-operations-grid">
          <div className="dashboard-primary-column">
            <section className="panel-section dashboard-activity-section" aria-labelledby="activity-heading">
              <div className="section-heading"><div><h2 id="activity-heading">Workspace activity</h2><p>Recent changes and runs across your team.</p></div><span className="dashboard-section-count">{activity.length} {activity.length === 1 ? "event" : "events"}</span></div>
              {activity.length ? <ol className="dashboard-activity-feed">{activity.map((event) => <li className={`activity-event activity-${event.kind}`} key={event.id}><span className="activity-event-mark" aria-hidden="true">{event.kind === "workflow" ? "◇" : event.kind === "run" ? "↻" : event.kind === "connection" ? "⌁" : "＋"}</span><div className="activity-event-copy"><Link href={event.href}><strong>{event.label}</strong><span>{event.detail}</span></Link></div><time dateTime={event.timestamp}>{formatDate(event.timestamp)}</time></li>)}</ol> : <div className="dashboard-feed-empty"><span className="empty-glyph">↻</span><div><strong>No activity yet</strong><p>Creating a workflow, connecting an app, or running an automation will show up here.</p></div></div>}
            </section>
            <section className="panel-section dashboard-workflows-section">
              <div className="section-heading"><div><h2>Workflows</h2><p>Your latest automation drafts and published flows.</p></div><Link href="/workflows">All workflows <span aria-hidden="true">↗</span></Link></div>
              {workflows.length ? <div className="workflow-table-wrap"><table className="data-table"><thead><tr><th>Name</th><th>Status</th><th>Version</th><th>Last updated</th><th /></tr></thead><tbody>{workflows.slice(0, 6).map((workflow) => <tr key={workflow.id}><td><Link className="table-primary-link" href={`/workflows/${workflow.id}`}>{workflow.name}</Link></td><td><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></td><td>{workflow.current_version_id ? "Saved" : "Draft"}</td><td>{formatDate(workflow.updated_at)}</td><td><Link className="row-open" href={`/workflows/${workflow.id}`} aria-label={`Open ${workflow.name}`}>↗</Link></td></tr>)}</tbody></table></div> : <div className="empty-panel"><div className="empty-glyph">◇</div><h3>Your first workflow starts here</h3><p>Start from a template or create your own flow.</p><Link className="button button-secondary" href="/workflows">Create a workflow</Link></div>}
            </section>
            <section className="panel-section dashboard-runs-section">
              <div className="section-heading"><div><h2>Recent runs</h2><p>Inspect the latest outcomes.</p></div><Link href="/history">Run history <span aria-hidden="true">↗</span></Link></div>
              {executions.length ? <div className="dashboard-run-list">{executions.slice(0, 5).map((execution) => <Link className="dashboard-run-row" href={`/workflows/${execution.workflow_id}/runs/${execution.id}`} key={execution.id}><span className={`run-state-mark run-state-${execution.status}`} aria-hidden="true">{execution.status === "succeeded" ? "✓" : execution.status === "failed" ? "!" : "·"}</span><span><strong>{workflowNames.get(execution.workflow_id) ?? "Workflow run"}</strong><small>{formatDate(execution.started_at)}</small></span><span className={`status-pill status-${execution.status}`}>{execution.status}</span></Link>)}</div> : <div className="empty-inline"><span className="empty-glyph">↻</span><span>No runs yet. Run a saved workflow to see its results here.</span></div>}
            </section>
          </div>
          <aside className="dashboard-side-column">
            <section className="panel-section dashboard-templates-section" aria-labelledby="template-heading">
              <div className="section-heading"><div><h2 id="template-heading">Start from a template</h2><p>Choose a flow, then tailor it to your apps.</p></div><span className="dashboard-section-count">3 starters</span></div>
              <div className="dashboard-template-list">{starterTemplates.map((template) => <article className="dashboard-template-card" key={template.id}>
                <div className="dashboard-template-meta"><span>{template.category}</span><span className="template-preview-label">Preview</span></div>
                <h3>{template.title}</h3><p>{template.summary}</p>
                <div className="template-flow-preview" aria-label={`Preview steps: ${template.steps.join(", ")}`}>{template.steps.map((step, index) => <span className="template-flow-piece" key={step}>{index > 0 && <span className="template-flow-link" aria-hidden="true">→</span>}<span className={`template-step ${step.includes("Slack") || step.includes("Sheets") ? "template-step-app" : ""}`}>{step}</span></span>)}</div>
                <small className="template-setup-note">{template.note}</small>
                <button className="template-use-button" type="button" onClick={() => void createWorkflowFromTemplate(template.id)} disabled={!workspaces.length || Boolean(creatingTemplate)}>{creatingTemplate === template.id ? "Creating…" : "Use this template"}</button>
              </article>)}</div>
            </section>
            <section className="panel-section dashboard-apps-section">
              <div className="section-heading"><div><h2>Apps for your workflows</h2><p>{providers.length ? `${providers.length} configured apps` : "Configured apps appear here."}</p></div><Link href="/integrations">Manage apps <span aria-hidden="true">↗</span></Link></div>
              {providerCatalogError ? <div className="empty-inline"><span>The app list could not be loaded.</span><Link href="/integrations">Try again in Integrations</Link></div> : providers.length ? <div className="dashboard-app-grid">{orderedProviders.slice(0, 8).map((provider) => {
                const connectedCount = connections.filter((connection) => connection.provider === provider.provider).length;
                return <Link className="dashboard-app-chip" href={`/integrations?provider=${encodeURIComponent(provider.provider)}`} key={provider.provider}><ProviderLogo src={provider.logo_url} name={provider.display_name} className="dashboard-app-logo" /><span><strong>{provider.display_name}</strong><small>{connectedCount === 1 ? "1 connected account" : connectedCount ? `${connectedCount} connected accounts` : "Ready to connect"}</small></span></Link>;
              })}<Link className="dashboard-app-more" href="/integrations">{providers.length > 8 ? `View all ${providers.length} apps` : "View integrations"} <span aria-hidden="true">↗</span></Link></div> : <div className="empty-inline"><span>No apps are ready to connect yet.</span><Link href="/integrations">Browse Integrations</Link></div>}
            </section>
            <section className="dashboard-plan-strip"><div><span>Current plan</span><strong>{organization?.plan ?? "—"}</strong></div><div><span>{organization?.trial_ends_at ? `Trial ends ${formatDate(organization.trial_ends_at)}` : "Subscription details in Settings"}</span><small>Billing handled by our payment provider</small></div><Link href="/settings#billing">Billing settings</Link></section>
          </aside>
        </div>
      </>}
    </div>
  );
}