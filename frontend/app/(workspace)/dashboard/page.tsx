"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type Execution, type Organization, type Workflow, type Workspace } from "@/lib/api";
import { formatDate } from "@/lib/api";

export default function DashboardPage() {
  const { accessToken } = useAuth();
  const router = useRouter();
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [workflows, setWorkflows] = useState<Workflow[]>([]);
  const [executions, setExecutions] = useState<Execution[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [creating, setCreating] = useState(false);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    Promise.all([
      apiRequest<Workspace[]>("/workspaces", accessToken),
      apiRequest<Organization[]>("/organizations", accessToken),
      apiRequest<Workflow[]>("/workflows", accessToken),
      apiRequest<Execution[]>("/executions?limit=8", accessToken),
    ]).then(([nextWorkspaces, nextOrganizations, nextWorkflows, nextExecutions]) => {
      if (!active) return;
      setWorkspaces(nextWorkspaces);
      setOrganizations(nextOrganizations);
      setWorkflows(nextWorkflows);
      setExecutions(nextExecutions);
    }).catch((requestError: unknown) => {
      if (active) setError(requestError instanceof Error ? requestError.message : "Could not load workspace data.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [accessToken]);

  async function createWorkflow() {
    if (!accessToken || !workspaces[0]) return;
    setCreating(true);
    setError("");
    const triggerId = crypto.randomUUID();
    const actionId = crypto.randomUUID();
    try {
      const workflow = await apiRequest<Workflow>("/workflows", accessToken, {
        method: "POST",
        body: JSON.stringify({
          workspace_id: workspaces[0].id,
          name: "Untitled workflow",
          definition: {
            nodes: [
              { id: triggerId, type: "trigger.manual", config: { label: "When I run this" }, position_x: 120, position_y: 120 },
              { id: actionId, type: "action.set", config: { label: "Set a value", value: "Hello from Sturdy" }, position_x: 440, position_y: 120 },
            ],
            connections: [{ source: triggerId, target: actionId }],
          },
        }),
      });
      router.push(`/workflows/${workflow.id}`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not create the workflow.");
      setCreating(false);
    }
  }

  const successfulRuns = executions.filter((execution) => execution.status === "succeeded").length;
  const activeWorkflows = workflows.filter((workflow) => workflow.status === "active").length;
  const organization = organizations[0];
  return (
    <div className="page-stack">
      <section className="page-heading-row">
        <div><p className="section-label">Your workspace</p><h1>Good work starts with a clear view.</h1><p>Keep an eye on the flows your team relies on.</p></div>
        <button className="button button-primary" type="button" onClick={createWorkflow} disabled={creating || !workspaces.length}>{creating ? "Creating…" : "＋ New workflow"}</button>
      </section>
      {error && <div className="inline-alert" role="alert"><strong>Workspace data could not load.</strong><span>{error}</span><button type="button" onClick={() => window.location.reload()}>Retry</button></div>}
      {loading ? <div className="loading-line">Loading workflows and run history…</div> : (
        <>
          {!workspaces.length && <div className="inline-alert" role="status"><strong>No workspace was found for this account.</strong><span>Apply the Supabase migration and sign up again, or ask an organization owner to invite you.</span></div>}
          <section className="metric-row" aria-label="Workspace summary">
            <article className="metric"><span>Workflows</span><strong>{workflows.length}</strong><small>{activeWorkflows} active</small></article>
            <article className="metric"><span>Recent runs</span><strong>{executions.length}</strong><small>Latest executions</small></article>
            <article className="metric"><span>Recent successes</span><strong>{successfulRuns}</strong><small>Among the latest runs</small></article>
            <article className="metric metric-plan"><span>Plan</span><strong>{organization?.plan ?? "—"}</strong><small>{organization ? `Trial ends ${formatDate(organization.trial_ends_at)}` : "No billing is active"}</small></article>
          </section>
          <section className="panel-section">
            <div className="section-heading"><div><h2>Workflows</h2><p>Build and maintain the automations your team depends on.</p></div><Link href="/workflows">All workflows <span aria-hidden="true">↗</span></Link></div>
            {workflows.length ? <div className="workflow-table-wrap"><table className="data-table"><thead><tr><th>Name</th><th>Status</th><th>Version</th><th>Last updated</th><th /></tr></thead><tbody>
              {workflows.slice(0, 6).map((workflow) => <tr key={workflow.id}><td><Link className="table-primary-link" href={`/workflows/${workflow.id}`}>{workflow.name}</Link></td><td><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></td><td>{workflow.current_version_id ? "Saved" : "Draft"}</td><td>{formatDate(workflow.updated_at)}</td><td><Link className="row-open" href={`/workflows/${workflow.id}`} aria-label={`Open ${workflow.name}`}>↗</Link></td></tr>)}
            </tbody></table></div> : <div className="empty-panel"><div className="empty-glyph">◇</div><h3>Your first workflow starts here</h3><p>Connect a trigger to an action, then keep every change in a version history.</p><button className="button button-secondary" type="button" onClick={createWorkflow} disabled={creating || !workspaces.length}>{creating ? "Creating…" : "Create a workflow"}</button></div>}
          </section>
          <section className="panel-section">
            <div className="section-heading"><div><h2>Recent runs</h2><p>See what ran and when.</p></div><Link href="/history">Run history <span aria-hidden="true">↗</span></Link></div>
            {executions.length ? <div className="workflow-table-wrap"><table className="data-table"><thead><tr><th>Run</th><th>Status</th><th>Started</th></tr></thead><tbody>{executions.slice(0, 5).map((execution) => <tr key={execution.id}><td className="mono-cell">{execution.id.slice(0, 8)}</td><td><span className={`status-pill status-${execution.status}`}>{execution.status}</span></td><td>{formatDate(execution.started_at)}</td></tr>)}</tbody></table></div> : <div className="empty-inline"><span className="empty-glyph">↻</span><span>No runs yet. Execution history will appear here after the isolated worker is connected.</span></div>}
          </section>
        </>
      )}
    </div>
  );
}