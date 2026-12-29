"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type ProductCopilotResponse, type ProductCopilotStatus, type SturdyAIStatus, type Workspace } from "@/lib/api";
import { SUPPORT_PREFILL_EVENT, SUPPORT_PREFILL_STORAGE_KEY } from "@/lib/support-prefill";

const allowedRoutes: Record<string, { path: string; label: string; requiresAuth: boolean }> = {
  about: { path: "/about", label: "About Sturdy", requiresAuth: false },
  product: { path: "/product", label: "Product", requiresAuth: false },
  pricing: { path: "/pricing", label: "Pricing", requiresAuth: false },
  security: { path: "/security", label: "Security", requiresAuth: false },
  ai_usage: { path: "/ai-usage", label: "AI use and copyright", requiresAuth: false },
  sign_in: { path: "/login", label: "Sign in", requiresAuth: false },
  sign_up: { path: "/signup", label: "Create an account", requiresAuth: false },
  dashboard: { path: "/dashboard", label: "Overview", requiresAuth: true },
  workflows: { path: "/workflows", label: "Workflows", requiresAuth: true },
  workflow_builder: { path: "/workflows/new/ai", label: "Workflow builder", requiresAuth: true },
  integrations: { path: "/integrations", label: "Integrations", requiresAuth: true },
  history: { path: "/history", label: "Run history", requiresAuth: true },
  support: { path: "/support", label: "Support", requiresAuth: true },
  settings: { path: "/settings", label: "Settings", requiresAuth: true },
};

type ProductCopilotProps = { surface: "public" | "workspace" };

export function ProductCopilot({ surface }: ProductCopilotProps) {
  const auth = useAuth();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [prompt, setPrompt] = useState("");
  const [disclosureAccepted, setDisclosureAccepted] = useState(false);
  const [available, setAvailable] = useState<boolean | null>(null);
  const [workspaceId, setWorkspaceId] = useState("");
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState<ProductCopilotResponse | null>(null);
  const [error, setError] = useState("");
  const activeRequest = useRef<AbortController | null>(null);

  useEffect(() => () => activeRequest.current?.abort(), []);

  useEffect(() => {
    if (!open) return;
    let active = true;
    async function checkAvailability() {
      try {
        if (surface === "public") {
          const status = await apiRequest<ProductCopilotStatus>("/ai/public-status");
          if (active) {
            setAvailable(status.available);
            setError("");
          }
          return;
        }
        if (!auth.accessToken || auth.status !== "ready") {
          if (active) {
            setAvailable(false);
            setError("Sign in to ask about your Sturdy workspace.");
          }
          return;
        }
        const workspaces = await apiRequest<Workspace[]>("/workspaces", auth.accessToken);
        const currentWorkspace = workspaces[0];
        if (!currentWorkspace) {
          if (active) {
            setAvailable(false);
            setError("No workspace is available for this account yet.");
          }
          return;
        }
        const status = await apiRequest<SturdyAIStatus>(`/ai/status?workspace_id=${encodeURIComponent(currentWorkspace.id)}`, auth.accessToken);
        if (active) {
          setWorkspaceId(currentWorkspace.id);
          setAvailable(status.available);
          setError("");
        }
      } catch (requestError) {
        if (active) {
          setAvailable(false);
          setError(requestError instanceof Error ? requestError.message : "AI help is unavailable right now.");
        }
      }
    }
    void checkAvailability();
    return () => { active = false; };
  }, [open, surface, auth.accessToken, auth.status]);

  async function askCopilot(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!prompt.trim() || !disclosureAccepted || !available || sending) return;
    if (surface === "workspace" && (!auth.accessToken || !workspaceId)) return;
    const controller = new AbortController();
    activeRequest.current = controller;
    setSending(true);
    setError("");
    const submittedPrompt = prompt.trim();
    try {
      const requestBody = { prompt: submittedPrompt, ai_disclosure_accepted: true };
      const response = surface === "public"
        ? await apiRequest<ProductCopilotResponse>("/ai/public-help", undefined, {
          method: "POST",
          body: JSON.stringify(requestBody),
          signal: controller.signal,
        })
        : await apiRequest<ProductCopilotResponse>("/ai/workspace-help", auth.accessToken!, {
          method: "POST",
          body: JSON.stringify({ ...requestBody, workspace_id: workspaceId }),
          signal: controller.signal,
        });
      setResult(response);
      setPrompt((current) => current === submittedPrompt ? "" : current);
    } catch (requestError) {
      if (!controller.signal.aborted) setError(requestError instanceof Error ? requestError.message : "Sturdy-v1 couldn’t answer just now. Try again.");
    } finally {
      if (activeRequest.current === controller) activeRequest.current = null;
      setSending(false);
    }
  }

  function openSuggestedRoute(routeKey: string | undefined) {
    if (!routeKey) return null;
    const route = allowedRoutes[routeKey];
    if (!route) return null;
    const destination = route.requiresAuth && surface === "public"
      ? `/login?next=${encodeURIComponent(route.path)}`
      : route.path;
    return <Link className="product-copilot-route" href={destination}>Open {route.label}<span aria-hidden="true">↗</span></Link>;
  }

  function reviewSupportPrefill() {
    if (!result?.support_prefill) return;
    try {
      sessionStorage.setItem(SUPPORT_PREFILL_STORAGE_KEY, JSON.stringify(result.support_prefill));
      window.dispatchEvent(new Event(SUPPORT_PREFILL_EVENT));
    } catch {
      setError("Could not prepare the support form in this browser. You can still open Support and write your request there.");
      return;
    }
    setOpen(false);
    router.push(surface === "public" ? "/login?next=%2Fsupport" : "/support");
  }

  return <div className={`product-copilot product-copilot-${surface}`}>
    {open && <section className="product-copilot-panel" role="dialog" aria-modal="false" aria-label="Sturdy product assistant">
      <header className="product-copilot-heading">
        <div><span className="product-copilot-mark" aria-hidden="true">✳</span><span><strong>Sturdy-v1</strong><small>Product help and workflow guidance</small></span></div>
        <button type="button" className="product-copilot-close" aria-label="Close Sturdy assistant" onClick={() => { activeRequest.current?.abort(); setOpen(false); }}>×</button>
      </header>
      <div className="product-copilot-content" aria-live="polite">
        {!result && <p className="product-copilot-welcome">Ask about Sturdy, find a page, or get guidance on what you can build. I only use approved Sturdy help and workspace capability information.</p>}
        {result && <article className="product-copilot-answer">
          <p>{result.answer}</p>
          {result.sources.length > 0 && <div className="product-copilot-sources"><span>Sources</span>{result.sources.map((source) => <span className="product-copilot-source" key={source.id}>{source.title}</span>)}</div>}
          {openSuggestedRoute(result.suggested_route?.key)}
          {result.support_prefill && <button className="product-copilot-route" type="button" onClick={reviewSupportPrefill}>Review a support request<span aria-hidden="true">↗</span></button>}
        </article>}
        {open && available === null && <p className="product-copilot-state">Checking assistant availability…</p>}
        {available === false && <p className="product-copilot-state">AI help isn’t available right now. You can still browse the <Link href="/product">product overview</Link> or <Link href="/support">Support page</Link>.</p>}
        {error && <p className="product-copilot-error" role="alert">{error}</p>}
      </div>
      <form className="product-copilot-form" onSubmit={askCopilot}>
        <label className="product-copilot-disclosure"><input type="checkbox" checked={disclosureAccepted} onChange={(event) => setDisclosureAccepted(event.target.checked)} /><span>{surface === "workspace" ? "My prompt and limited workspace app availability may be processed by an external AI service. I won’t include secrets or sensitive personal data." : "My prompt may be processed by an external AI service. I won’t include secrets or sensitive personal data."}</span></label>
        <textarea value={prompt} onChange={(event) => setPrompt(event.target.value)} maxLength={1500} rows={3} aria-label="Ask about Sturdy" placeholder="How do I build and save a workflow?" />
        <div className="product-copilot-form-footer"><Link href="/ai-usage">AI use notice</Link><button type="submit" disabled={available !== true || sending || !prompt.trim() || !disclosureAccepted}>{sending ? "Thinking…" : "Ask Sturdy"}<span aria-hidden="true">↗</span></button></div>
      </form>
    </section>}
    <button className="product-copilot-launcher" type="button" aria-expanded={open} aria-label={open ? "Close Sturdy assistant" : surface === "public" ? "Ask Sturdy" : "Sturdy assistant"} onClick={() => { setError(""); setOpen((current) => !current); }}>
      <span className="product-copilot-launcher-mark" aria-hidden="true">✳</span><span>{surface === "public" ? "Ask Sturdy" : "Sturdy assistant"}</span>
    </button>
  </div>;
}