"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type SturdyAIStatus, type Workflow, type Workspace } from "@/lib/api";

const examples = [
  "When I run it, turn these lead details into a clean handoff for my team.",
  "Summarize customer notes and format the result into clear fields.",
  "Take information I provide and prepare a concise status update.",
];

export default function AIWorkflowComposerPage() {
  const { accessToken } = useAuth();
  const router = useRouter();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [status, setStatus] = useState<SturdyAIStatus | null>(null);
  const [prompt, setPrompt] = useState("");
  const [disclosureAccepted, setDisclosureAccepted] = useState(false);
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);
  const [error, setError] = useState("");
  const runnableApps = status?.apps?.filter((app) => app.runnable_operations.length > 0) ?? [];

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    async function loadBuilder() {
      try {
        const workspaces = await apiRequest<Workspace[]>("/workspaces", accessToken!);
        const selectedWorkspace = workspaces[0] ?? null;
        if (!active) return;
        setWorkspace(selectedWorkspace);
        if (selectedWorkspace) {
          const assistantStatus = await apiRequest<SturdyAIStatus>(`/ai/status?workspace_id=${encodeURIComponent(selectedWorkspace.id)}`, accessToken!);
          if (active) setStatus(assistantStatus);
        }
      } catch {
        if (active) setStatus(null);
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadBuilder();
    return () => { active = false; };
  }, [accessToken]);

  async function buildWorkflow(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !workspace || !status?.available || !disclosureAccepted || !prompt.trim() || creating) return;
    setCreating(true);
    setError("");
    try {
      const name = prompt.trim().replace(/\s+/g, " ").slice(0, 68).replace(/[.!?]+$/, "") || "AI workflow draft";
      const workflow = await apiRequest<Workflow>("/workflows", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, name, definition: { nodes: [], connections: [] } }),
      });
      sessionStorage.setItem(`sturdy:ai-build-prompt:${workflow.id}`, JSON.stringify({ prompt: prompt.trim(), workspaceId: workspace.id, accepted: true }));
      router.push(`/workflows/${workflow.id}?build=ai`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not start this workflow draft. Try again.");
      setCreating(false);
    }
  }

  return <div className="ai-composer-page">
    <header className="ai-composer-header"><Link href="/workflows" className="ai-composer-back">← Workflows</Link><span className="ai-composer-product">Sturdy workflow builder</span><Link href="/ai-usage" className="ai-composer-policy">How AI-assisted drafting works</Link></header>
    <div className="ai-composer-layout">
      <section className="ai-composer-main">
        <div className="ai-composer-intro"><span className="ai-composer-symbol" aria-hidden="true">✳</span><p className="section-label">Start with the outcome</p><h1>What should your workflow take care of?</h1><p>Describe the steps in plain language. Sturdy-v1 will prepare a draft you can review and edit in the canvas.</p></div>
        <form className="ai-composer-form" onSubmit={buildWorkflow}>
          <label htmlFor="ai-workflow-prompt">Describe the workflow you want to build</label>
          <textarea id="ai-workflow-prompt" maxLength={2000} rows={6} value={prompt} onChange={(event) => setPrompt(event.target.value)} placeholder="When a lead comes in, clean up the details and prepare a message for my team…" required />
          <div className="ai-composer-form-meta"><span>Be specific about the trigger, information, and outcome.</span><span>{prompt.length}/2000</span></div>
          <div className="ai-example-chips" aria-label="Example prompts">{examples.map((example) => <button key={example} type="button" onClick={() => setPrompt(example)}>{example}</button>)}</div>
          <label className="ai-composer-consent"><input type="checkbox" checked={disclosureAccepted} onChange={(event) => setDisclosureAccepted(event.target.checked)} /><span>I understand my prompt is processed by an external AI service. I won’t include credentials or sensitive personal data.</span></label>
          {error && <div className="inline-alert" role="alert">{error}</div>}
          {!loading && (!status?.available || !workspace) && <div className="ai-composer-unavailable" role="status"><strong>AI drafting isn’t available right now.</strong><span>You can still create a workflow and build it in the editor.</span><Link href="/workflows">Open the workflow builder</Link></div>}
          <button className="button button-primary ai-composer-submit" type="submit" disabled={loading || creating || !workspace || !status?.available || !prompt.trim() || !disclosureAccepted}>{creating ? "Opening your canvas…" : loading ? "Checking availability…" : "Build workflow"}<span aria-hidden="true">↗</span></button>
        </form>
      </section>
      <aside className="ai-composer-aside">
        <div className="ai-composer-canvas-preview" aria-hidden="true"><div className="ai-preview-grid"/><span className="ai-preview-node ai-preview-trigger">Trigger</span><span className="ai-preview-connector"/><span className="ai-preview-node ai-preview-action">Edit Fields</span><span className="ai-preview-connector"/><span className="ai-preview-node ai-preview-app">App action</span><span className="ai-preview-cursor">✳</span></div>
        <section className="ai-composer-app-capabilities" aria-label="Available app actions">
          <h2>App actions available here</h2>
          {status?.app_catalog_available === false ? <p>The app list isn’t available right now. Sturdy will not guess or replace an app you name.</p>
            : runnableApps.length ? <ul>{runnableApps.slice(0, 4).map((app) => <li key={app.provider}><strong>{app.display_name}</strong><span>{app.connected ? "Account connected" : "Needs connection"}</span><small>{app.runnable_operations.map((operation) => operation.title).join(", ")}</small></li>)}</ul>
              : <p>No app actions can be drafted in this workspace right now. If you request an unavailable app step, Sturdy will explain the limitation instead of making a different workflow.</p>}
          <p className="ai-composer-app-consent">If an available app needs a connection, review the draft first, then choose Connect on its canvas node and approve sign-in yourself. Your workspace may require an owner or admin to connect it.</p>
        </section>
        <section className="ai-composer-assurance"><h2>Draft first. You stay in control.</h2><ul><li>Only operations Sturdy can execute are allowed in drafts.</li><li>Opening the canvas creates an empty workflow. Generated steps stay unsaved until you select Save version.</li><li>Nothing runs automatically; review and edit the draft on the canvas first.</li></ul></section>
        <p className="ai-composer-disclosure">Sturdy-v1 is a Sturdy product label powered by AnyRouter and upstream models. Routing may change; generated output may be inaccurate, non-unique, or not copyright-cleared.</p>
      </aside>
    </div>
  </div>;
}