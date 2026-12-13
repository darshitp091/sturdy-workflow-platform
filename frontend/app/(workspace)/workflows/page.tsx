"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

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
  const [aiStatusError, setAIStatusError] = useState("");
  const [prompt, setPrompt] = useState("");
  const [maxDrafts, setMaxDrafts] = useState(1);
  const [disclosureAccepted, setDisclosureAccepted] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [savingDraft, setSavingDraft] = useState<number | null>(null);
  const [aiError, setAIError] = useState("");
  const [aiMessage, setAIMessage] = useState("");
  const [drafts, setDrafts] = useState<WorkflowDraft[]>([]);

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
          } catch (statusError: unknown) {
            if (active) setAIStatusError(statusError instanceof Error ? statusError.message : "AI availability could not be checked.");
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

  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Build and maintain</p><h1>Workflows</h1><p>One place for every automation your team depends on.</p></div><Link className="button button-primary" href="/dashboard">Create from overview</Link></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    {!loading && workspaces[0] && <section className="ai-workflow-panel" aria-labelledby="ai-workflow-title">
      <div className="ai-workflow-heading"><div><p className="section-label">Workflow design assistant</p><h2 id="ai-workflow-title">Create a draft with Sturdy-v1</h2><p>Describe work for Sturdy to help structure. You can ask for up to three separate drafts; they are not run together.</p></div><span className="ai-provider-badge">Powered by AnyRouter</span></div>
      <div className="ai-workflow-disclosure"><strong>Drafts only, always reviewed.</strong><span>Prompts are sent to AnyRouter and its current upstream model. Sturdy does not send connected account credentials, workspace records, or workflow history; do not include secrets or sensitive personal data. Generated drafts are never saved or run automatically.</span><Link href="/ai-usage">Read the AI use notice ↗</Link></div>
      {aiStatus && <p className="ai-operations-note">Draftable in this deployment: {aiStatus.operations.map((operation) => operation.title).join(", ")}. Other catalog providers may be connectable but are not necessarily runnable.</p>}
      <form className="ai-workflow-form" onSubmit={generateDrafts}>
        <label htmlFor="workflow-ai-prompt">What should this automation do?</label>
        <textarea id="workflow-ai-prompt" maxLength={2000} value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="Example: Create a manual flow that prepares a short lead summary for my team to review." required rows={4} />
        <div className="ai-workflow-form-actions"><label className="ai-draft-count">Separate drafts<select value={maxDrafts} onChange={(event) => setMaxDrafts(Number(event.target.value))}><option value={1}>1 draft</option><option value={2}>2 drafts</option><option value={3}>3 drafts</option></select></label><span>{prompt.length}/2000 characters</span></div>
        <label className="ai-consent"><input type="checkbox" checked={disclosureAccepted} onChange={(event) => setDisclosureAccepted(event.target.checked)} /><span>I understand my prompt is processed by AnyRouter and an upstream model, and I will not include credentials or sensitive personal data.</span></label>
        {aiStatusError && <p className="ai-status-message" role="status">AI availability could not be checked: {aiStatusError}</p>}
        {!aiStatusError && aiStatus && !aiStatus.available && <p className="ai-status-message" role="status">Sturdy-v1 is not enabled yet. The server-side AnyRouter key and AI feature flag must be configured first.</p>}
        {aiError && <div className="inline-alert" role="alert">{aiError}</div>}
        {aiMessage && <p className="ai-result-message" role="status">{aiMessage}</p>}
        <button className="button button-primary" type="submit" disabled={!aiStatus?.available || !disclosureAccepted || !prompt.trim() || generating}>{generating ? "Preparing draft…" : "Generate reviewable draft"}</button>
      </form>
      {drafts.length > 0 && <div className="ai-draft-list" aria-label="Generated workflow drafts">{drafts.map((draft, index) => <article className="ai-draft-card" key={`${draft.name}-${index}`}><div><span className="ai-draft-tag">Draft {index + 1}</span><h3>{draft.name}</h3><p>{draft.summary}</p></div><ol aria-label="Draft steps">{draft.definition.nodes.map((node) => <li key={node.id}><strong>{String(node.config.label ?? node.type)}</strong><small>{node.type}</small></li>)}</ol>{draft.required_setup.length > 0 && <div className="ai-draft-setup"><strong>Configure before running</strong><ul>{draft.required_setup.map((item) => <li key={item}>{item}</li>)}</ul></div>}<button className="button button-secondary" type="button" onClick={() => void saveDraft(draft, index)} disabled={savingDraft !== null}>{savingDraft === index ? "Saving…" : "Save and review in editor"}</button></article>)}</div>}
    </section>}
    {loading ? <div className="loading-line">Loading workflows…</div> : workflows.length ? <div className="workflow-card-grid">{workflows.map((workflow) => <Link className="workflow-card" href={`/workflows/${workflow.id}`} key={workflow.id}><div className="workflow-card-top"><span className="workflow-card-icon">◇</span><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></div><h2>{workflow.name}</h2><p>{workflow.current_version_id ? "Versioned workflow" : "Draft workflow"}</p><div className="workflow-card-meta"><span>Updated {formatDate(workflow.updated_at)}</span><span aria-hidden="true">↗</span></div></Link>)}</div> : !loading && <div className="empty-panel"><div className="empty-glyph">◇</div><h3>No workflows yet</h3><p>Create a reviewable draft above or start with a blank workflow from the overview.</p><Link className="button button-secondary" href="/dashboard">Go to overview</Link></div>}
  </div>;
}