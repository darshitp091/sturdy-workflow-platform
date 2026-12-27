"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type SturdyAIStatus, type Workflow, type WorkflowDraftHandoff, type WorkflowDraftResponse, type Workspace } from "@/lib/api";

const MAX_AI_PROMPT_LENGTH = 2000;

export default function AIWorkflowComposerPage() {
  const { accessToken } = useAuth();
  const router = useRouter();
  const activeRequest = useRef<AbortController | null>(null);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [status, setStatus] = useState<SturdyAIStatus | null>(null);
  const [prompt, setPrompt] = useState("");
  const [followUp, setFollowUp] = useState("");
  const [clarificationAnswers, setClarificationAnswers] = useState<string[]>([]);
  const [clarification, setClarification] = useState<Extract<WorkflowDraftResponse, { state: "needs_clarification" }> | null>(null);
  const [unsupported, setUnsupported] = useState<Extract<WorkflowDraftResponse, { state: "unsupported" }> | null>(null);
  const [disclosureAccepted, setDisclosureAccepted] = useState(false);
  const [loading, setLoading] = useState(true);
  const [statusRetryCount, setStatusRetryCount] = useState(0);
  const [statusCheckFailed, setStatusCheckFailed] = useState(false);
  const [creating, setCreating] = useState(false);
  const [requestPhase, setRequestPhase] = useState<"idle" | "drafting" | "opening">("idle");
  const [error, setError] = useState("");
  const runnableApps = status?.apps?.filter((app) => app.runnable_operations.length > 0) ?? [];
  const firstRunnableApp = runnableApps[0];
  const firstRunnableOperation = firstRunnableApp?.runnable_operations[0];
  const appExample = firstRunnableApp?.provider === "slack" && firstRunnableOperation?.type === "action.slack.send_message"
    ? 'When I run this workflow, send Slack a message saying "Daily check-in complete".'
    : firstRunnableApp?.provider === "google-sheet" && firstRunnableOperation?.type === "action.google_sheets.append_row"
      ? 'When I run this workflow, append a row with "New lead" and "Needs review" to Google Sheets.'
      : null;
  const examples = [
    'When I run this workflow, set the value to "Ready for review".',
    'Create a manual workflow that sets the value to "Follow up today".',
    ...(appExample ? [appExample] : []),
  ];
  const clarificationHistory = clarificationAnswers.map((answer, index) => `Answer ${index + 1}: ${answer}`).join("\n");
  const clarificationPromptPrefix = `${prompt.trim()}${clarificationHistory ? `\n\nClarifications so far:\n${clarificationHistory}` : ""}\n\nAdditional details: `;
  const followUpRemaining = Math.max(0, MAX_AI_PROMPT_LENGTH - clarificationPromptPrefix.length);

  useEffect(() => () => activeRequest.current?.abort(), []);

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
        if (active) {
          setStatus(null);
          setStatusCheckFailed(true);
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadBuilder();
    return () => { active = false; };
  }, [accessToken, statusRetryCount]);

  async function generateWorkflowDrafts(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !workspace || !status?.available || !disclosureAccepted || !prompt.trim() || creating) return;
    if (clarification && (!followUp.trim() || clarificationPromptPrefix.length + followUp.trim().length > MAX_AI_PROMPT_LENGTH)) return;
    setCreating(true);
    setRequestPhase("drafting");
    setError("");
    setUnsupported(null);
    const controller = new AbortController();
    activeRequest.current = controller;
    let handoffStorageKey: string | null = null;
    try {
      const requestPrompt = clarification
        ? `${clarificationPromptPrefix}${followUp.trim()}`
        : prompt.trim();
      const answersForNextRequest = clarification && followUp.trim()
        ? [...clarificationAnswers, followUp.trim()]
        : clarificationAnswers;
      const result = await apiRequest<WorkflowDraftResponse>("/ai/workflow-drafts", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, prompt: requestPrompt, max_drafts: 1, ai_disclosure_accepted: true }),
        signal: controller.signal,
      });
      if (result.prompt_usage) {
        setStatus((current) => current ? { ...current, prompt_usage: result.prompt_usage } : current);
      }
      if (result.state === "needs_clarification") {
        setClarification(result);
        setClarificationAnswers(answersForNextRequest);
        setFollowUp("");
        return;
      }
      if (result.state === "unsupported") {
        setClarification(null);
        setClarificationAnswers([]);
        setFollowUp("");
        setUnsupported(result);
        return;
      }
      if (controller.signal.aborted) return;
      if (!result.definition.nodes.length || result.auto_saved || result.auto_executed) {
        throw new Error("The workflow draft could not be verified. No workflow was created; please try again.");
      }

      const token = crypto.randomUUID();
      handoffStorageKey = `sturdy:ai-build-draft:${token}`;
      const handoff: WorkflowDraftHandoff = {
        workspace_id: workspace.id,
        disclosure_accepted: true,
        result,
      };
      sessionStorage.setItem(handoffStorageKey, JSON.stringify(handoff));
      setRequestPhase("opening");
      const workflow = await apiRequest<Workflow>("/workflows", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, name: result.name, definition: { nodes: [], connections: [] } }),
      });
      setClarification(null);
      setClarificationAnswers([]);
      setFollowUp("");
      router.push(`/workflows/${workflow.id}?aiDraft=${encodeURIComponent(token)}`);
    } catch (requestError) {
      if (handoffStorageKey) {
        try { sessionStorage.removeItem(handoffStorageKey); } catch { /* browser storage may be unavailable */ }
      }
      if (!controller.signal.aborted) setError(requestError instanceof Error ? requestError.message : "Could not start this workflow draft. Try again.");
    } finally {
      if (activeRequest.current === controller) activeRequest.current = null;
      setCreating(false);
      setRequestPhase("idle");
    }
  }

  function cancelDraftRequest() {
    if (requestPhase === "drafting") activeRequest.current?.abort();
  }

  return <div className="ai-composer-page">
    <header className="ai-composer-header"><Link href="/workflows" className="ai-composer-back">← Workflows</Link><span className="ai-composer-product">Sturdy workflow builder</span><Link href="/ai-usage" className="ai-composer-policy">How AI-assisted drafting works</Link></header>
    <div className="ai-composer-layout">
      <section className="ai-composer-main">
        <div className="ai-composer-intro"><span className="ai-composer-symbol" aria-hidden="true">✳</span><p className="section-label">Start with the outcome</p><h1>What should your workflow take care of?</h1><p>Describe the steps in plain language. Sturdy-v1 will prepare a draft you can review and edit in the canvas.</p></div>
        <form className="ai-composer-form" onSubmit={generateWorkflowDrafts}>
          <label htmlFor="ai-workflow-prompt">Describe the workflow you want to build</label>
          <textarea id="ai-workflow-prompt" maxLength={MAX_AI_PROMPT_LENGTH} rows={6} value={prompt} onChange={(event) => { setPrompt(event.target.value); setUnsupported(null); setClarification(null); setClarificationAnswers([]); setFollowUp(""); }} placeholder='When I run this workflow, set the value to "Ready for review"…' required />
          <div className="ai-composer-form-meta"><span>Be specific about the trigger, information, and outcome.</span><span>{prompt.length}/{MAX_AI_PROMPT_LENGTH}</span></div>
          {status?.prompt_usage && <div className="ai-composer-prompt-usage" role="status">
            {status.prompt_usage.monthly_limit > 0
              ? <><strong>{status.prompt_usage.prompts_remaining.toLocaleString()} of {status.prompt_usage.monthly_limit.toLocaleString()} prompts left</strong><span>{status.prompt_usage.prompts_used.toLocaleString()} used this month on {status.prompt_usage.plan}.</span></>
              : <><strong>Choose Standard or Pro to use the AI workflow builder.</strong><span>Monthly prompt allowances depend on your organization’s plan.</span></>}
          </div>}
          <div className="ai-example-chips" aria-label="Example prompts">{examples.map((example) => <button key={example} type="button" onClick={() => { setPrompt(example); setClarification(null); setClarificationAnswers([]); setFollowUp(""); setUnsupported(null); }}>{example}</button>)}</div>
          <label className="ai-composer-consent"><input type="checkbox" checked={disclosureAccepted} onChange={(event) => setDisclosureAccepted(event.target.checked)} /><span>I understand my prompt is processed by an external AI service. I won’t include credentials or sensitive personal data.</span></label>
          {error && <div className="inline-alert" role="alert">{error}</div>}
          {clarification && <section className="ai-composer-result ai-composer-clarification" role="status">
            <strong>One more detail is needed</strong><p>{clarification.message}</p>
            <ul>{clarification.questions.map((question) => <li key={question}>{question}</li>)}</ul>
            <label htmlFor="ai-workflow-follow-up">Your answer</label>
            <textarea id="ai-workflow-follow-up" value={followUp} onChange={(event) => setFollowUp(event.target.value)} maxLength={followUpRemaining} rows={3} placeholder="Add the detail Sturdy needs…" />
            <span className="ai-composer-follow-up-limit">{followUp.length} entered; {followUpRemaining} characters remain in the full request. Previous answers are retained.</span>
          </section>}
          {unsupported && <section className="ai-composer-result ai-composer-unsupported" role="status">
            <strong>No workflow was created</strong><p>{unsupported.message}</p>
            <ul>{unsupported.unsupported_steps.map((step, index) => <li key={`${step.app}-${step.operation}-${index}`}><b>{step.app}: {step.operation}</b><span>{step.reason}</span></li>)}</ul>
            <Link href="/integrations">Review available app connections</Link>
          </section>}
          {creating && requestPhase === "drafting" && <button className="button button-secondary ai-composer-cancel" type="button" onClick={cancelDraftRequest}>Cancel draft</button>}
          {!loading && (!status?.available || !workspace) && <div className="ai-composer-unavailable" role={statusCheckFailed ? "alert" : "status"}>
            <strong>{statusCheckFailed ? "We couldn’t check AI availability." : "AI drafting isn’t available right now."}</strong>
            <span>You can still create a workflow and build it in the editor.</span>
            {statusCheckFailed && <button type="button" onClick={() => { setLoading(true); setStatusCheckFailed(false); setStatusRetryCount((count) => count + 1); }}>Check again</button>}
            <Link href="/workflows">Open the workflow builder</Link>
          </div>}
          <button className="button button-primary ai-composer-submit" type="submit" disabled={loading || creating || !workspace || !status?.available || !status.prompt_usage?.monthly_limit || status.prompt_usage.prompts_remaining <= 0 || !prompt.trim() || !disclosureAccepted || Boolean(clarification && (!followUp.trim() || followUpRemaining === 0 || clarificationPromptPrefix.length + followUp.trim().length > MAX_AI_PROMPT_LENGTH))}>{requestPhase === "drafting" ? "Preparing your draft…" : requestPhase === "opening" ? "Opening your canvas…" : loading ? "Checking availability…" : clarification ? "Answer and build" : unsupported ? "Try a supported request" : "Build workflow"}<span aria-hidden="true">↗</span></button>
        </form>
      </section>
      <aside className="ai-composer-aside">
        <div className="ai-composer-canvas-preview" aria-hidden="true"><div className="ai-preview-grid"/><span className="ai-preview-node ai-preview-trigger">Trigger</span><span className="ai-preview-connector"/><span className="ai-preview-node ai-preview-action">Edit Fields</span><span className="ai-preview-connector"/><span className="ai-preview-node ai-preview-app">App action</span><span className="ai-preview-cursor">✳</span></div>
        <section className="ai-composer-app-capabilities" aria-label="Available app actions">
          <h2>Steps available to draft</h2>
          {status?.operations.length ? <ul>{status.operations.map((operation) => <li key={operation.type}><strong>{operation.title}</strong><span>Available</span><small>{operation.type === "trigger.manual" ? "Starts when you run the saved workflow." : operation.type === "action.set" ? "Sets one fixed value; it does not transform or summarize incoming data." : "Uses a registered app action; connect an account if the editor asks you to."}</small></li>)}</ul>
            : <p>Workflow steps couldn’t be loaded. Try checking again or continue in the editor.</p>}
          <h2>App accounts</h2>
          {status?.app_catalog_available === false ? <p>The app list isn’t available right now. Sturdy will not guess or replace an app you name.</p>
            : runnableApps.length ? <ul>{runnableApps.slice(0, 4).map((app) => <li key={app.provider}><strong>{app.display_name}</strong><span>{app.connected ? "Account connected" : "Needs connection"}</span><small>{app.runnable_operations.map((operation) => operation.title).join(", ")}</small></li>)}</ul>
              : <p>No app actions can be drafted in this workspace right now. If you request an unavailable app step, Sturdy will explain the limitation instead of making a different workflow.</p>}
          <p className="ai-composer-app-consent">If an available app needs a connection, review the draft first, then choose Connect on its canvas node and approve sign-in yourself. Your workspace may require an owner or admin to connect it.</p>
        </section>
        <section className="ai-composer-assurance"><h2>Draft first. You stay in control.</h2><ul><li>Only operations Sturdy can execute are allowed in drafts.</li><li>The canvas opens only after Sturdy returns a valid graph. Generated steps stay unsaved until you select Save version.</li><li>Nothing runs automatically; review and edit the draft on the canvas first.</li></ul></section>
        <p className="ai-composer-disclosure">Sturdy-v1 is powered by the third-party AI provider configured for this deployment. Generated output may be inaccurate, non-unique, or not copyright-cleared.</p>
      </aside>
    </div>
  </div>;
}