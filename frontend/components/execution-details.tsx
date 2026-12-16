"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, formatDate, type Execution, type ExecutionStep, type Workflow } from "@/lib/api";

function stepErrorMessage(error: unknown): string {
  if (error && typeof error === "object" && "message" in error && typeof error.message === "string") {
    const message = error.message;
    if (/\b(?:Paddle|AnyRouter|Nango|Supabase|Redis|RQ|Docker|API[_ -]?key|environment|configuration|egress|worker|container|secret|TypeError|ValueError|KeyError|FileNotFoundError|RuntimeError|TimeoutError|ConnectionError|Traceback|Exception)\b/i.test(message)) {
      return "This step couldn’t finish. Review its settings or contact support if it keeps failing.";
    }
    return message;
  }
  return "This step didn’t finish. Review its settings or contact support if it keeps failing.";
}

export default function ExecutionDetailsPage() {
  const params = useParams<{ executionId?: string; workflowId?: string; runId?: string }>();
  const executionId = params.runId ?? params.executionId ?? "";
  const routeWorkflowId = params.workflowId;
  const router = useRouter();
  const { accessToken } = useAuth();
  const [execution, setExecution] = useState<Execution | null>(null);
  const [steps, setSteps] = useState<ExecutionStep[]>([]);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [error, setError] = useState("");
  const [replaying, setReplaying] = useState(false);
  const [replayingStepId, setReplayingStepId] = useState("");

  useEffect(() => {
    if (!accessToken || !executionId) return;
    let active = true;
    let terminal = false;
    let refreshing = false;
    const refresh = async () => {
      if (terminal || refreshing) return;
      refreshing = true;
      try {
        const nextExecution = await apiRequest<Execution>(`/executions/${encodeURIComponent(executionId)}`, accessToken);
        if (routeWorkflowId && nextExecution.workflow_id !== routeWorkflowId) {
          if (active) setError("This run doesn’t belong to the selected workflow.");
          terminal = true;
          return;
        }
        const [nextSteps, nextWorkflow] = await Promise.all([
          apiRequest<ExecutionStep[]>(`/executions/${encodeURIComponent(executionId)}/steps`, accessToken),
          apiRequest<Workflow>(`/workflows/${encodeURIComponent(nextExecution.workflow_id)}`, accessToken),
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
  }, [accessToken, executionId, routeWorkflowId]);

  async function replayWholeRun() {
    if (!accessToken || !execution || execution.status !== "failed" || replaying) return;
    setReplaying(true);
    setError("");
    try {
      const newExecution = await apiRequest<{ id: string }>(`/executions/${encodeURIComponent(execution.id)}/replay`, accessToken, { method: "POST" });
      router.push(`/workflows/${execution.workflow_id}/runs/${newExecution.id}`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not replay this run.");
      setReplaying(false);
    }
  }

  async function replayStep(step: ExecutionStep) {
    if (!accessToken || !execution || !step.replayable || replayingStepId) return;
    if (step.node_type !== "action.set" && !window.confirm("This step may have reached the connected app before it failed. Retrying could create a duplicate action. Continue?")) return;
    setReplayingStepId(step.id);
    setError("");
    try {
      const newExecution = await apiRequest<{ id: string }>(
        `/executions/${encodeURIComponent(execution.id)}/steps/${encodeURIComponent(step.id)}/replay`,
        accessToken,
        { method: "POST" },
      );
      router.push(`/workflows/${execution.workflow_id}/runs/${newExecution.id}`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not replay this step.");
      setReplayingStepId("");
    }
  }

  return <div className="page-stack execution-detail-page">
    <section className="page-heading-row">
      <div><Link className="execution-detail-back" href="/history">← Run history</Link><p className="section-label">Execution trace</p><h1>{workflow?.name ?? "Workflow run"}</h1><p>{execution ? `Started ${formatDate(execution.started_at)} · run ${execution.id.slice(0, 12)}` : "Loading run details…"}</p></div>
      <div className="run-header-actions">{execution?.status === "failed" && <button className="button button-secondary" type="button" onClick={() => void replayWholeRun()} disabled={replaying || Boolean(replayingStepId)}>{replaying ? "Queueing replay…" : "Replay full workflow"}</button>}{execution && <span className={`status-pill status-${execution.status}`}>{execution.status}</span>}</div>
    </section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    {!execution && !error && <div className="execution-detail-loading" role="status">Loading the saved execution record…</div>}
    {execution && <section className="step-list" aria-label="Execution steps">
      {steps.length ? steps.map((step, index) => <article className={`step-card step-card-${step.status}`} key={step.id}>
        <div className="step-marker">{index + 1}</div>
        <div className="step-content">
          <div className="step-heading"><div><small>STEP {index + 1}</small><h2>{step.node_label || (step.node_id ? `Workflow step ${index + 1}` : "Execution")}</h2></div><span className={`status-pill status-${step.status}`}>{step.status}</span></div>
          <p className="step-timing">Started {formatDate(step.started_at)} · Finished {formatDate(step.finished_at)}</p>
          {step.status === "failed" && <div className="step-failure-heading"><p className="step-error-copy">{stepErrorMessage(step.error)}</p>{step.replayable && <button className="button button-secondary button-compact step-replay-button" type="button" disabled={Boolean(replayingStepId) || replaying} onClick={() => void replayStep(step)}>{replayingStepId === step.id ? "Queueing step…" : "Replay this step"}</button>}</div>}
          {step.input !== null && <details><summary>Input data</summary><pre>{JSON.stringify(step.input, null, 2)}</pre></details>}
          {step.output !== null && <details><summary>Output data</summary><pre>{JSON.stringify(step.output, null, 2)}</pre></details>}
          {step.error !== null && <details><summary>Failure details</summary><pre>{stepErrorMessage(step.error)}</pre></details>}
        </div>
      </article>) : <div className="empty-inline"><span>{execution.status === "queued" || execution.status === "running" ? "Waiting for the first step to finish…" : "No step details were recorded for this run."}</span></div>}
    </section>}
  </div>;
}