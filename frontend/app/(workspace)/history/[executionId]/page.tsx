"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, formatDate, type Execution, type ExecutionStep, type Workflow } from "@/lib/api";

export default function ExecutionDetailsPage() {
  const params = useParams<{ executionId: string }>();
  const router = useRouter();
  const { accessToken } = useAuth();
  const [execution, setExecution] = useState<Execution | null>(null);
  const [steps, setSteps] = useState<ExecutionStep[]>([]);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [error, setError] = useState("");
  const [replaying, setReplaying] = useState(false);

  useEffect(() => {
    if (!accessToken || !params.executionId) return;
    let active = true;
    let terminal = false;
    let refreshing = false;
    const refresh = async () => {
      if (terminal || refreshing) return;
      refreshing = true;
      try {
        const nextExecution = await apiRequest<Execution>(`/executions/${params.executionId}`, accessToken);
        const [nextSteps, nextWorkflow] = await Promise.all([
          apiRequest<ExecutionStep[]>(`/executions/${params.executionId}/steps`, accessToken),
          apiRequest<Workflow>(`/workflows/${nextExecution.workflow_id}`, accessToken),
        ]);
        if (!active) return;
        setExecution(nextExecution);
        setSteps(nextSteps);
        setWorkflow(nextWorkflow);
        terminal = ["succeeded", "failed", "cancelled"].includes(nextExecution.status);
      } catch (requestError) {
        if (active) setError(requestError instanceof Error ? requestError.message : "Could not load this run.");
        terminal = true;
      } finally {
        refreshing = false;
      }
    };
    void refresh();
    const interval = window.setInterval(() => { void refresh(); }, 2000);
    return () => {
      active = false;
      window.clearInterval(interval);
    };
  }, [accessToken, params.executionId]);

  async function replay() {
    if (!accessToken || !execution || execution.status !== "failed") return;
    setReplaying(true);
    setError("");
    try {
      const newExecution = await apiRequest<{ id: string }>(`/executions/${execution.id}/replay`, accessToken, { method: "POST" });
      router.push(`/history/${newExecution.id}`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not replay this run.");
      setReplaying(false);
    }
  }

  return <div className="page-stack">
    <section className="page-heading-row"><div><Link className="back-link" href="/history">← Run history</Link><p className="section-label">Execution trace</p><h1>{workflow?.name ?? "Workflow run"}</h1><p>{execution ? `Run ${execution.id.slice(0, 12)} · started ${formatDate(execution.started_at)}` : "Loading run details…"}</p></div><div className="run-header-actions">{execution?.status === "failed" && <button className="button button-secondary" type="button" onClick={replay} disabled={replaying}>{replaying ? "Queueing replay…" : "Replay run"}</button>}{execution && <span className={`status-pill status-${execution.status}`}>{execution.status}</span>}</div></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    {execution && <section className="step-list" aria-label="Execution steps">
      {steps.length ? steps.map((step, index) => <article className="step-card" key={step.id}><div className="step-marker">{index + 1}</div><div className="step-content"><div className="step-heading"><div><small>STEP {index + 1}</small><h2>{step.node_id ? `Node ${step.node_id.slice(0, 8)}` : "Execution"}</h2></div><span className={`status-pill status-${step.status}`}>{step.status}</span></div><p className="step-timing">Started {formatDate(step.started_at)} · Finished {formatDate(step.finished_at)}</p>{step.input !== null && <details><summary>Input data</summary><pre>{JSON.stringify(step.input, null, 2)}</pre></details>}{step.output !== null && <details><summary>Output data</summary><pre>{JSON.stringify(step.output, null, 2)}</pre></details>}{step.error !== null && <div className="step-error"><strong>What happened</strong><pre>{JSON.stringify(step.error, null, 2)}</pre></div>}</div></article>) : <div className="empty-inline"><span>{execution.status === "queued" || execution.status === "running" ? "Waiting for the worker to report its first step…" : "No step records were returned for this run."}</span></div>}
    </section>}
  </div>;
}