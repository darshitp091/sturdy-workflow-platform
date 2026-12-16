"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { apiRequest, formatDate, type Execution, type Workflow } from "@/lib/api";

const destinations = [
  { href: "/dashboard", label: "Overview", description: "Workspace summary" },
  { href: "/workflows", label: "Workflows", description: "Build and manage automations" },
  { href: "/history", label: "Run history", description: "Review workflow runs" },
  { href: "/integrations", label: "Integrations", description: "Connect apps" },
  { href: "/support", label: "Support", description: "Get help and track requests" },
  { href: "/settings", label: "Settings", description: "Account and organization settings" },
];

type WorkspaceTopbarProps = {
  activeLabel: string;
  accessToken: string | null;
  email: string;
  onSignOut: () => Promise<void>;
};

export function WorkspaceTopbar({ activeLabel, accessToken, email, onSignOut }: WorkspaceTopbarProps) {
  const router = useRouter();
  const searchInput = useRef<HTMLInputElement>(null);
  const [searchOpen, setSearchOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [failedRuns, setFailedRuns] = useState<Execution[]>([]);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    void Promise.allSettled([
      apiRequest<Workflow[]>("/workflows", accessToken),
      apiRequest<Execution[]>("/executions?limit=8", accessToken),
    ]).then(([workflowResult, executionResult]) => {
      if (!active) return;
      if (workflowResult.status === "fulfilled") setWorkflows(workflowResult.value);
      if (executionResult.status === "fulfilled") setFailedRuns(executionResult.value.filter((run) => run.status === "failed"));
    });
    return () => { active = false; };
  }, [accessToken]);

  useEffect(() => {
    function handleShortcut(event: KeyboardEvent) {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setSearchOpen(true);
      }
      if (event.key === "Escape") {
        setSearchOpen(false);
        setQuery("");
      }
    }
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, []);

  useEffect(() => {
    if (searchOpen) searchInput.current?.focus();
  }, [searchOpen]);

  const searchResults = useMemo(() => {
    const needle = query.trim().toLowerCase();
    const pages = destinations.filter((item) => !needle || `${item.label} ${item.description}`.toLowerCase().includes(needle));
    const matchingWorkflows = workflows.filter((item) => !needle || item.name.toLowerCase().includes(needle));
    return { pages, workflows: matchingWorkflows.slice(0, 6) };
  }, [query, workflows]);

  function navigate(href: string) {
    setSearchOpen(false);
    setQuery("");
    router.push(href);
  }

  function closeSearch() {
    setSearchOpen(false);
    setQuery("");
  }

  return <>
    <header className="app-topbar">
      <div className="breadcrumb"><span>Sturdy</span><span aria-hidden="true">/</span><strong>{activeLabel}</strong></div>
      <div className="topbar-status"><span className="signal-dot" /> Preview</div>
      <div className="topbar-tools">
        <button className="workspace-search-trigger" type="button" onClick={() => setSearchOpen(true)} aria-label="Search workspace">
          <span aria-hidden="true">⌕</span><span className="workspace-search-label">Search pages and workflows</span><kbd>Ctrl K</kbd>
        </button>
        <details className="topbar-popover">
          <summary className="topbar-icon-button" aria-label={`Run alerts${failedRuns.length ? `, ${failedRuns.length} failed runs` : ""}`}>
            <svg aria-hidden="true" viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" strokeWidth="1.7"><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M10 21h4" /></svg>{failedRuns.length > 0 && <span className="topbar-alert-count">{failedRuns.length}</span>}
          </summary>
          <div className="topbar-popover-panel topbar-notifications">
            <div className="topbar-popover-heading"><strong>Run alerts</strong><Link href="/history">Run history</Link></div>
            {failedRuns.length ? failedRuns.slice(0, 5).map((run) => <Link className="topbar-notification-item" href={`/workflows/${run.workflow_id}/runs/${run.id}`} key={run.id}>
              <span className="topbar-notification-dot" /><span><strong>Workflow run failed</strong><small>{formatDate(run.started_at)}</small></span>
            </Link>) : <p className="topbar-empty-notifications">No recent failed runs.</p>}
          </div>
        </details>
        <details className="topbar-popover topbar-account-menu">
          <summary className="topbar-account-trigger" aria-label="Open account menu">
            <span className="avatar-mark">{email.slice(0, 1).toUpperCase() || "S"}</span><span className="topbar-account-name">{email || "Account"}</span><span aria-hidden="true">⌄</span>
          </summary>
          <div className="topbar-popover-panel topbar-account-panel">
            <strong className="topbar-account-email">{email || "Signed-in account"}</strong>
            <Link href="/settings">Account settings</Link>
            <button type="button" onClick={() => void onSignOut()}>Sign out</button>
          </div>
        </details>
      </div>
    </header>
    {searchOpen && <div className="workspace-search-backdrop" onMouseDown={(event) => { if (event.target === event.currentTarget) closeSearch(); }}>
      <section className="workspace-search-dialog" role="dialog" aria-modal="true" aria-label="Search Sturdy">
        <label className="workspace-search-input-wrap"><span aria-hidden="true">⌕</span><input ref={searchInput} value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Search pages and workflows" aria-label="Search pages and workflows" /><kbd>ESC</kbd></label>
        <div className="workspace-search-results">
          {searchResults.pages.length > 0 && <><p className="workspace-search-section-label">Pages</p>{searchResults.pages.map((item) => <button type="button" key={item.href} onClick={() => navigate(item.href)}><span><strong>{item.label}</strong><small>{item.description}</small></span><span aria-hidden="true">↗</span></button>)}</>}
          {searchResults.workflows.length > 0 && <><p className="workspace-search-section-label">Workflows</p>{searchResults.workflows.map((workflow) => <button type="button" key={workflow.id} onClick={() => navigate(`/workflows/${workflow.id}`)}><span><strong>{workflow.name}</strong><small>{workflow.status === "active" ? "Active workflow" : "Inactive workflow"}</small></span><span aria-hidden="true">◇</span></button>)}</>}
          {!searchResults.pages.length && !searchResults.workflows.length && <p className="workspace-search-no-results">No pages or workflows match “{query}”.</p>}
        </div>
      </section>
    </div>}
  </>;
}