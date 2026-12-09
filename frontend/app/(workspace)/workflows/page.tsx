"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, formatDate, type Workflow } from "@/lib/api";

export default function WorkflowsPage() {
  const { accessToken } = useAuth();
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    apiRequest<Workflow[]>("/workflows", accessToken).then((items) => {
      if (active) setWorkflows(items);
    }).catch((requestError: unknown) => {
      if (active) setError(requestError instanceof Error ? requestError.message : "Could not load workflows.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [accessToken]);

  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Build and maintain</p><h1>Workflows</h1><p>One place for every automation your team depends on.</p></div><Link className="button button-primary" href="/dashboard">Create from overview</Link></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    {loading ? <div className="loading-line">Loading workflows…</div> : workflows.length ? <div className="workflow-card-grid">{workflows.map((workflow) => <Link className="workflow-card" href={`/workflows/${workflow.id}`} key={workflow.id}><div className="workflow-card-top"><span className="workflow-card-icon">◇</span><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></div><h2>{workflow.name}</h2><p>{workflow.current_version_id ? "Versioned workflow" : "Draft workflow"}</p><div className="workflow-card-meta"><span>Updated {formatDate(workflow.updated_at)}</span><span aria-hidden="true">↗</span></div></Link>)}</div> : <div className="empty-panel"><div className="empty-glyph">◇</div><h3>No workflows yet</h3><p>Create your first flow from the overview. The trigger and action are ready to edit.</p><Link className="button button-secondary" href="/dashboard">Go to overview</Link></div>}
  </div>;
}