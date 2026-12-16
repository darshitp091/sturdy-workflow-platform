"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, formatDate, type SturdyAIStatus, type Workflow, type WorkflowDraft, type WorkflowDraftResponse, type Workspace } from "@/lib/api";

export default function WorkflowsPage() {
  const { accessToken } = useAuth();
  const router = useRouter();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [aiStatus, setAIStatus] = useState<SturdyAIStatus | null>(null);
  const [prompt, setPrompt] = useState("");
  const [maxDrafts, setMaxDrafts] = useState(1);
  const [disclosureAccepted, setDisclosureAccepted] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [savingDraft, setSavingDraft] = useState<number | null>(null);
  const [aiError, setAIError] = useState("");
  const [aiMessage, setAIMessage] = useState("");
  const [drafts, setDrafts] = useState<WorkflowDraft[]>([]);
  const [workflowQuery, setWorkflowQuery] = useState("");
  const [workflowStatus, setWorkflowStatus] = useState("all");
  const [workflowSort, setWorkflowSort] = useState("updated");
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!accessToken) return;
    const token = accessToken;
    let active = true;
    async function loadWorkflows() {
      try {
        const [availableWorkspaces, items] = await Promise.all([
          apiRequest<Workspace[]>("/workspaces", token),
          apiRequest<Workflow[]>("/workflows", token),
        ]);
        if (!active) return;
        setWorkspaces(availableWorkspaces);
        setWorkflows(items);
        if (availableWorkspaces[0]) {
          try {
            const status = await apiRequest<SturdyAIStatus>(`/ai/status?workspace_id=${encodeURIComponent(availableWorkspaces[0].id)}`, token);
            if (active) setAIStatus(status);
          } catch {
            if (active) setAIStatus(null);
          }
        }
      } catch (requestError: unknown) {
        if (active) setError(requestError instanceof Error ? requestError.message : "Could not load workflows.");
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadWorkflows();
    return () => { active = false; };
  }, [accessToken]);

  async function generateDrafts(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const workspace = workspaces[0];
    if (!accessToken || !workspace || !disclosureAccepted || !aiStatus?.available || generating) return;
    setGenerating(true);
    setAIError("");
    setAIMessage("");
    setDrafts([]);
    try {
      const result = await apiRequest<WorkflowDraftResponse>("/ai/workflow-drafts", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, prompt, max_drafts: maxDrafts, ai_disclosure_accepted: disclosureAccepted }),
      });
      setAIMessage(result.message);
      setDrafts(result.drafts);
    } catch (requestError: unknown) {
      setAIError(requestError instanceof Error ? requestError.message : "Sturdy-v1 could not create a draft.");
    } finally {
      setGenerating(false);
    }
  }

  async function saveDraft(draft: WorkflowDraft, index: number) {
    const workspace = workspaces[0];
    if (!accessToken || !workspace || savingDraft !== null) return;
    setSavingDraft(index);
    setAIError("");
    try {
      const workflow = await apiRequest<Workflow>("/workflows", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, name: draft.name, definition: draft.definition }),
      });
      router.push(`/workflows/${workflow.id}`);
    } catch (requestError: unknown) {
      setAIError(requestError instanceof Error ? requestError.message : "The workflow draft could not be saved.");
      setSavingDraft(null);
    }
  }

  async function createWorkflow() {
    const workspace = workspaces[0];
    if (!accessToken || !workspace || creating) return;
    setCreating(true);
    setError("");
    const triggerId = crypto.randomUUID();
    const actionId = crypto.randomUUID();
    try {
      const workflow = await apiRequest<Workflow>("/workflows", accessToken, {
        method: "POST",
        body: JSON.stringify({
          workspace_id: workspace.id,
          name: "Untitled workflow",
          definition: {
            nodes: [
              { id: triggerId, type: "trigger.manual", config: { label: "When I run this" }, position_x: 120, position_y: 120 },
              { id: actionId, type: "action.set", config: { label: "Edit Fields", value: "Hello from Sturdy" }, position_x: 440, position_y: 120 },
            ],
            connections: [{ source: triggerId, target: actionId }],
          },
        }),
      });
      router.push(`/workflows/${workflow.id}`);
    } catch (requestError: unknown) {
      setError(requestError instanceof Error ? requestError.message : "Could not create the workflow.");
      setCreating(false);
    }
  }

  const visibleWorkflows = useMemo(() => workflows
    .filter((workflow) => (workflowStatus === "all" || workflow.status === workflowStatus)
      && (!workflowQuery.trim() || workflow.name.toLowerCase().includes(workflowQuery.trim().toLowerCase())))
    .sort((left, right) => workflowSort === "name"
      ? left.name.localeCompare(right.name)
      : new Date(right.updated_at).getTime() - new Date(left.updated_at).getTime()),
  [workflows, workflowQuery, workflowSort, workflowStatus]);

  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Build and maintain</p><h1>Workflows</h1><p>One place for every automation your team depends on.</p></div><button className="button button-primary" type="button" onClick={() => void createWorkflow()} disabled={creating || !workspaces.length}>{creating ? "Creating…" : "+ New workflow"}</button></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    <section className="panel-section workflow-list-section">
      <div className="section-heading"><div><h2>Your workflows</h2><p>Find an automation and open it to edit or run a saved version.</p></div></div>
      <div className="workflow-filter-bar" aria-label="Filter and sort workflows">
        <label className="workflow-filter-search"><span className="sr-only">Search workflows</span><input aria-label="Search workflows" value={workflowQuery} onChange={(event) => setWorkflowQuery(event.target.value)} placeholder="Search workflows" /></label>
        <label><span className="sr-only">Filter by workflow status</span><select aria-label="Filter by workflow status" value={workflowStatus} onChange={(event) => setWorkflowStatus(event.target.value)}><option value="all">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select></label>
        <label><span className="sr-only">Sort workflows</span><select aria-label="Sort workflows" value={workflowSort} onChange={(event) => setWorkflowSort(event.target.value)}><option value="updated">Last updated</option><option value="name">Name</option></select></label>
        <span className="filter-count">{visibleWorkflows.length} workflows</span>
      </div>
      {loading ? <div className="loading-line">Loading workflows…</div> : visibleWorkflows.length ? <div className="workflow-table-wrap"><table className="data-table"><thead><tr><th>Name</th><th>Status</th><th>Version</th><th>Last updated</th><th /></tr></thead><tbody>
        {visibleWorkflows.map((workflow) => <tr key={workflow.id}><td><Link className="table-primary-link" href={`/workflows/${workflow.id}`}>{workflow.name}</Link></td><td><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></td><td>{workflow.current_version_id ? "Saved" : "Draft"}</td><td>{formatDate(workflow.updated_at)}</td><td><Link className="workflow-table-action" href={`/workflows/${workflow.id}`}>Open</Link></td></tr>)}
      </tbody></table></div> : workflows.length ? <div className="empty-panel"><h3>No workflows match these filters</h3><p>Try a different name or status.</p></div> : !loading && <div className="empty-panel"><div className="empty-glyph">◇</div><h3>No workflows yet</h3><p>Create a workflow to start automating a process.</p><button className="button button-secondary" type="button" onClick={() => void createWorkflow()} disabled={creating}>{creating ? "Creating…" : "+ New workflow"}</button></div>}
    </section>
    {!loading && workspaces[0] && (aiStatus?.available ? <section className="ai-workflow-panel" aria-labelledby="ai-workflow-title">
      <div className="ai-workflow-heading"><div><p className="section-label">Workflow design assistant</p><h2 id="ai-workflow-title">Create a draft with Sturdy-v1</h2><p>Describe a process and review a suggested workflow before saving it.</p></div><span className="ai-provider-badge">AI-assisted drafting</span></div>
      <div className="ai-workflow-disclosure"><strong>Drafts only, always reviewed.</strong><span>Your prompt is processed by our AI provider and an upstream model. Sturdy does not send connected account credentials, workspace records, or workflow history; do not include secrets or sensitive personal data. Generated drafts are never saved or run automatically.</span><Link href="/ai-usage">Read the AI use notice</Link></div>
      {aiStatus && <p className="ai-operations-note">Drafts can include: {aiStatus.operations.map((operation) => operation.title).join(", ") || "no runnable workflow steps right now"}.</p>}
      <form className="ai-workflow-form" onSubmit={generateDrafts}>
        <label htmlFor="workflow-ai-prompt">What should this automation do?</label>
        <textarea id="workflow-ai-prompt" maxLength={2000} value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="Example: Prepare a short lead summary for my team to review." required rows={4} />
        <div className="ai-workflow-form-actions"><label className="ai-draft-count">Separate drafts<select value={maxDrafts} onChange={(event) => setMaxDrafts(Number(event.target.value))}><option value={1}>1 draft</option><option value={2}>2 drafts</option><option value={3}>3 drafts</option></select></label><span>{prompt.length}/2000 characters</span></div>
        <label className="ai-consent"><input type="checkbox" checked={disclosureAccepted} onChange={(event) => setDisclosureAccepted(event.target.checked)} /><span>I understand my prompt is processed by an external AI service, and I will not include credentials or sensitive personal data.</span></label>
        {aiError && <div className="inline-alert" role="alert">{aiError}</div>}
        {aiMessage && <p className="ai-result-message" role="status">{aiMessage}</p>}
        <button className="button button-primary" type="submit" disabled={!disclosureAccepted || !prompt.trim() || generating}>{generating ? "Preparing draft…" : "Generate reviewable draft"}</button>
      </form>
      {drafts.length > 0 && <div className="ai-draft-list" aria-label="Generated workflow drafts">{drafts.map((draft, index) => <article className="ai-draft-card" key={`${draft.name}-${index}`}><div><span className="ai-draft-tag">Draft {index + 1}</span><h3>{draft.name}</h3><p>{draft.summary}</p></div><ol aria-label="Draft steps">{draft.definition.nodes.map((node) => <li key={node.id}><strong>{String(node.config.label ?? node.type.replace(/[._]/g, " "))}</strong></li>)}</ol>{draft.required_setup.length > 0 && <div className="ai-draft-setup"><strong>Set up before running</strong><ul>{draft.required_setup.map((item) => <li key={item}>{item}</li>)}</ul></div>}<button className="button button-secondary" type="button" onClick={() => void saveDraft(draft, index)} disabled={savingDraft !== null}>{savingDraft === index ? "Saving…" : "Save and review in editor"}</button></article>)}</div>}
    </section> : <section className="ai-coming-soon-card" aria-label="Workflow design assistant">
      <span className="ai-coming-soon-label">Coming soon</span><div><strong>Describe a workflow in plain language</strong><p>AI-assisted drafting is not available yet. You can build and save workflows in the editor.</p></div><Link href="/ai-usage">Learn about AI-assisted features</Link>
    </section>)}
  </div>;
}