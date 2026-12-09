"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, formatDate, type Execution, type Workflow } from "@/lib/api";

export default function HistoryPage() {
  const { accessToken } = useAuth();
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    Promise.all([apiRequest<Execution[]>("/executions?limit=100", accessToken), apiRequest<Workflow[]>("/workflows", accessToken)])
      .then(([runs, items]) => { if (active) { setExecutions(runs); setWorkflows(items); } })
      .catch((requestError: unknown) => { if (active) setError(requestError instanceof Error ? requestError.message : "Could not load run history."); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accessToken]);

  const names = new Map(workflows.map((workflow) => [workflow.id, workflow.name]));
  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Execution trace</p><h1>Run history</h1><p>Every execution and step belongs to its organization.</p></div></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    {loading ? <div className="loading-line">Loading run history…</div> : executions.length ? <div className="workflow-table-wrap"><table className="data-table"><thead><tr><th>Workflow</th><th>Status</th><th>Started</th><th>Run ID</th></tr></thead><tbody>{executions.map((run) => <tr key={run.id}><td><Link className="table-primary-link" href={`/workflows/${run.workflow_id}`}>{names.get(run.workflow_id) ?? "Workflow"}</Link></td><td><span className={`status-pill status-${run.status}`}>{run.status}</span></td><td>{formatDate(run.started_at)}</td><td className="mono-cell"><Link className="table-primary-link" href={`/history/${run.id}`}>{run.id.slice(0, 12)}</Link></td></tr>)}</tbody></table></div> : <div className="empty-panel"><div className="empty-glyph">↻</div><h3>No executions recorded</h3><p>Runs appear here after they’re added to the isolated worker queue.</p></div>}
  </div>;
}