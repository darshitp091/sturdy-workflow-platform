"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, formatDate, type Execution, type Workflow } from "@/lib/api";

export default function HistoryPage() {
  const { accessToken } = useAuth();
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [workflowFilter, setWorkflowFilter] = useState("all");
  const [statusFilter, setStatusFilter] = useState("all");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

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
  const filteredExecutions = useMemo(() => executions.filter((run) => {
    const runDate = new Date(run.started_at);
    const from = fromDate ? new Date(`${fromDate}T00:00:00`) : null;
    const through = toDate ? new Date(`${toDate}T23:59:59.999`) : null;
    return (workflowFilter === "all" || run.workflow_id === workflowFilter)
      && (statusFilter === "all" || (statusFilter === "running" ? ["queued", "running"].includes(run.status) : run.status === statusFilter))
      && (!from || runDate >= from)
      && (!through || runDate <= through);
  }), [executions, fromDate, statusFilter, toDate, workflowFilter]);

  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Execution trace</p><h1>Run history</h1><p>Review outcomes, timings, and step details for your workflows.</p></div></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    <section className="history-filter-bar" aria-label="Filter run history">
      <label><span className="sr-only">Workflow</span><select aria-label="Filter by workflow" value={workflowFilter} onChange={(event) => setWorkflowFilter(event.target.value)}><option value="all">All workflows</option>{workflows.map((workflow) => <option value={workflow.id} key={workflow.id}>{workflow.name}</option>)}</select></label>
      <label><span className="sr-only">Run status</span><select aria-label="Filter by run status" value={statusFilter} onChange={(event) => setStatusFilter(event.target.value)}><option value="all">All statuses</option><option value="succeeded">Succeeded</option><option value="failed">Failed</option><option value="running">Running or queued</option></select></label>
      <label><span className="sr-only">From date</span><input aria-label="Runs from date" type="date" value={fromDate} onChange={(event) => setFromDate(event.target.value)} /></label>
      <label><span className="sr-only">To date</span><input aria-label="Runs through date" type="date" value={toDate} min={fromDate || undefined} onChange={(event) => setToDate(event.target.value)} /></label>
      <span className="filter-count">{filteredExecutions.length} of {executions.length} runs</span>
    </section>
    {loading ? <div className="loading-line">Loading run history…</div> : filteredExecutions.length ? <div className="workflow-table-wrap"><table className="data-table"><thead><tr><th>Workflow</th><th>Status</th><th>Started</th><th>Run ID</th></tr></thead><tbody>{filteredExecutions.map((run) => <tr key={run.id}><td><Link className="table-primary-link" href={`/workflows/${run.workflow_id}/runs/${run.id}`}>{names.get(run.workflow_id) ?? "Workflow"}</Link></td><td><span className={`status-pill status-${run.status}`}>{run.status === "queued" ? "Queued" : run.status}</span></td><td>{formatDate(run.started_at)}</td><td className="mono-cell"><Link className="table-primary-link" href={`/workflows/${run.workflow_id}/runs/${run.id}`}>{run.id.slice(0, 12)}</Link></td></tr>)}</tbody></table></div> : executions.length ? <div className="empty-panel"><div className="empty-glyph">⌕</div><h3>No runs match these filters</h3><p>Change the workflow, status, or date range to see more results.</p></div> : !loading && <div className="empty-panel"><div className="empty-glyph">↻</div><h3>No runs yet</h3><p>Runs will appear here after you run a saved workflow.</p></div>}
  </div>;
}