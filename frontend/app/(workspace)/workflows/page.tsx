"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { ConfirmDialog } from "@/components/confirm-dialog";
import { WorkflowRowMenu } from "@/components/workflow-row-menu";
import { apiRequest, formatDate, type Workflow, type Workspace } from "@/lib/api";

export default function WorkflowsPage() {
  const { accessToken } = useAuth();
  const router = useRouter();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [workflowQuery, setWorkflowQuery] = useState("");
  const [workflowStatus, setWorkflowStatus] = useState("all");
  const [workflowSort, setWorkflowSort] = useState("updated");
  const [creating, setCreating] = useState(false);
  const [deletableOrganizationIds, setDeletableOrganizationIds] = useState<Set<string>>(new Set());
  const [deleteTarget, setDeleteTarget] = useState<Workflow | null>(null);
  const [deletingWorkflow, setDeletingWorkflow] = useState(false);
  const [notice, setNotice] = useState("");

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
        const organizationIds = [...new Set(availableWorkspaces.map((workspace) => workspace.organization_id))];
        const memberResults = await Promise.allSettled(organizationIds.map((organizationId) => apiRequest<{ role: string }>(`/organizations/${encodeURIComponent(organizationId)}/members`, token)));
        if (active) setDeletableOrganizationIds(new Set(memberResults.flatMap((result, index) => result.status === "fulfilled" && ["owner", "admin"].includes(result.value.role) ? [organizationIds[index]] : [])));
      } catch (requestError: unknown) {
        if (active) setError(requestError instanceof Error ? requestError.message : "Could not load workflows.");
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadWorkflows();
    return () => { active = false; };
  }, [accessToken]);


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

  async function deleteWorkflow() {
    if (!accessToken || !deleteTarget || deletingWorkflow) return;
    setDeletingWorkflow(true);
    setError("");
    try {
      await apiRequest<void>(`/workflows/${deleteTarget.id}`, accessToken, { method: "DELETE" });
      setWorkflows((current) => current.filter((workflow) => workflow.id !== deleteTarget.id));
      setNotice(`${deleteTarget.name} was deleted.`);
      setDeleteTarget(null);
    } catch (requestError: unknown) {
      setError(requestError instanceof Error ? requestError.message : "Could not delete this workflow.");
      setDeleteTarget(null);
    } finally {
      setDeletingWorkflow(false);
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
    <section className="page-heading-row workflows-heading"><div><p className="section-label">Build and maintain</p><h1 tabIndex={-1} data-dialog-focus-fallback>Workflows</h1><p>One place for every automation your team depends on.</p></div><div className="workflows-heading-actions"><button className="button button-secondary" type="button" onClick={() => void createWorkflow()} disabled={creating || !workspaces.length}>{creating ? "Creating…" : "+ New workflow"}</button><Link className="button button-primary" href="/workflows/new/ai">✳ Build with AI</Link></div></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    {notice && <div className="inline-success" role="status">{notice}</div>}
    <section className="panel-section workflow-list-section">
      <div className="section-heading"><div><h2>Your workflows</h2><p>Find an automation and open it to edit or run a saved version.</p></div></div>
      <div className="workflow-filter-bar" aria-label="Filter and sort workflows">
        <label className="workflow-filter-search"><span className="sr-only">Search workflows</span><input aria-label="Search workflows" value={workflowQuery} onChange={(event) => setWorkflowQuery(event.target.value)} placeholder="Search workflows" /></label>
        <label><span className="sr-only">Filter by workflow status</span><select aria-label="Filter by workflow status" value={workflowStatus} onChange={(event) => setWorkflowStatus(event.target.value)}><option value="all">All statuses</option><option value="active">Active</option><option value="inactive">Inactive</option></select></label>
        <label><span className="sr-only">Sort workflows</span><select aria-label="Sort workflows" value={workflowSort} onChange={(event) => setWorkflowSort(event.target.value)}><option value="updated">Last updated</option><option value="name">Name</option></select></label>
        <span className="filter-count">{visibleWorkflows.length} workflows</span>
      </div>
      {loading ? <div className="loading-line">Loading workflows…</div> : visibleWorkflows.length ? <div className="workflow-table-wrap"><table className="data-table"><thead><tr><th>Name</th><th>Status</th><th>Version</th><th>Last updated</th><th /></tr></thead><tbody>
        {visibleWorkflows.map((workflow) => <tr key={workflow.id}><td><Link className="table-primary-link" href={`/workflows/${workflow.id}`}>{workflow.name}</Link></td><td><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></td><td>{workflow.current_version_id ? "Saved" : "Draft"}</td><td>{formatDate(workflow.updated_at)}</td><td className="workflow-row-actions"><Link className="workflow-table-action" href={`/workflows/${workflow.id}`}>Open</Link>{deletableOrganizationIds.has(workflow.organization_id) && <WorkflowRowMenu workflowName={workflow.name} onDelete={() => setDeleteTarget(workflow)} />}</td></tr>)}
      </tbody></table></div> : workflows.length ? <div className="empty-panel"><h3>No workflows match these filters</h3><p>Try a different name or status.</p></div> : !loading && <div className="empty-panel"><div className="empty-glyph">◇</div><h3>No workflows yet</h3><p>Create a workflow to start automating a process.</p><button className="button button-secondary" type="button" onClick={() => void createWorkflow()} disabled={creating}>{creating ? "Creating…" : "+ New workflow"}</button></div>}
    </section>
    <Link className="workflows-ai-entry" href="/workflows/new/ai"><span className="workflows-ai-entry-icon" aria-hidden="true">✳</span><span><strong>Build a workflow with AI</strong><small>Describe the outcome and review an editable draft in the canvas.</small></span><span className="workflows-ai-entry-cta">Open AI builder <span aria-hidden="true">↗</span></span></Link>
    {deleteTarget && <ConfirmDialog
      title="Delete workflow"
      description={`“${deleteTarget.name}” and its saved versions and run history will be permanently deleted. This can’t be undone.`}
      confirmLabel="Delete workflow"
      busyLabel="Deleting…"
      busy={deletingWorkflow}
      onCancel={() => setDeleteTarget(null)}
      onConfirm={() => { void deleteWorkflow(); }}
    />}
  </div>;
}