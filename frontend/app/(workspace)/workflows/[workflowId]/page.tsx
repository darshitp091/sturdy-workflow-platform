"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import type { DragEvent, KeyboardEvent, PointerEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, normalizeWorkflowDefinition, type Workflow, type WorkflowDefinition, type WorkflowNode } from "@/lib/api";

const coreNodeCatalog = [
  { type: "action.set", title: "Set a value", group: "Core", description: "Return a value to the next step" },
];
type NodeCatalogItem = { type: string; title: string; group: string; description: string; provider?: string };
const providerNodeCatalog: NodeCatalogItem[] = [
  { type: "action.google_sheets.append_row", title: "Append a row", group: "Google Sheets", provider: "google-sheet", description: "Add a row to a connected spreadsheet" },
  { type: "action.slack.send_message", title: "Send a message", group: "Slack", provider: "slack", description: "Post a message to a connected channel" },
];
const nodeCatalog: NodeCatalogItem[] = [...coreNodeCatalog, ...providerNodeCatalog];
const providerNodeByType = new Map(providerNodeCatalog.map((node) => [node.type, node]));
const triggerCatalog = [
  { type: "trigger.manual", title: "Manual trigger", description: "Start a run by hand" },
];

const emptyDefinition: WorkflowDefinition = { nodes: [], connections: [] };
const canvasWidth = 1480;
const canvasHeight = 900;
const nodeWidth = 244;
const nodeHeight = 112;
const supportedNodeTypes = new Set(["trigger.manual", "action.set", ...providerNodeCatalog.map((node) => node.type)]);

type ValidationResult = { errors: string[]; isValid: boolean };
type NodeDrag = { id: string; pointerId: number; clientX: number; clientY: number; x: number; y: number };
type WorkspaceConnection = { id: string; provider: string; nango_integration_id: string | null; created_at: string };
type ProviderCatalogEntry = { provider: string; workflow_ready: boolean; runnable_operations: { type: string; title: string }[] };
type ConnectionsResponse = { connections: WorkspaceConnection[]; can_manage: boolean };

function nodeLabel(node: WorkflowNode): string {
  return typeof node.config.label === "string" && node.config.label.trim() ? node.config.label : node.type;
}

function validateDefinition(
  definition: WorkflowDefinition,
  workspaceConnections: WorkspaceConnection[],
  runnableNodeTypes: Set<string>,
): ValidationResult {
  const { nodes, connections } = definition;
  const errors: string[] = [];
  if (!nodes.length) return { errors: ["Add a manual trigger before running this workflow."], isValid: false };

  const nodeIds = new Set(nodes.map((node) => node.id));
  if (nodeIds.size !== nodes.length) errors.push("Every workflow node must have a unique ID.");
  const triggerNodes = nodes.filter((node) => node.type === "trigger.manual");
  if (triggerNodes.length !== 1) {
    errors.push(triggerNodes.length ? "Use exactly one manual trigger." : "Add one manual trigger to start the workflow.");
  }
  if (nodes.some((node) => !supportedNodeTypes.has(node.type))) {
    errors.push("This workflow contains an operation that is not enabled in the current runner.");
  }
  for (const node of nodes) {
    const operation = providerNodeByType.get(node.type);
    if (!operation) continue;
    if (!runnableNodeTypes.has(node.type)) {
      errors.push(`${operation.group} operations are not enabled in this deployment.`);
    }
    const connectionId = node.config.connection_record_id;
    if (!workspaceConnections.some((connection) => connection.id === connectionId && connection.provider === operation.provider)) {
      errors.push(`Select a connected ${operation.group} account for ${nodeLabel(node)}.`);
    }
    if (node.type === "action.google_sheets.append_row") {
      if (typeof node.config.spreadsheet_id !== "string" || !node.config.spreadsheet_id.trim()) errors.push("Enter a Google spreadsheet ID.");
      if (typeof node.config.range !== "string" || !node.config.range.trim()) errors.push("Enter a Google Sheets range.");
      if (!Array.isArray(node.config.values) || !node.config.values.length) errors.push("Add at least one cell value for the new row.");
    } else {
      if (typeof node.config.channel !== "string" || !/^[A-Z0-9]{2,80}$/.test(node.config.channel)) errors.push("Enter a Slack channel ID.");
      if (typeof node.config.text !== "string" || !node.config.text.trim()) errors.push("Enter a Slack message.");
    }
  }

  const outgoing = new Map(nodes.map((node) => [node.id, [] as string[]]));
  const incomingCount = new Map(nodes.map((node) => [node.id, 0]));
  const seenConnections = new Set<string>();
  for (const connection of connections) {
    const key = `${connection.source}:${connection.target}`;
    if (!nodeIds.has(connection.source) || !nodeIds.has(connection.target)) {
      errors.push("Every connection must point to an existing node.");
      continue;
    }
    if (connection.source === connection.target) {
      errors.push("A node cannot connect to itself.");
      continue;
    }
    if (seenConnections.has(key)) {
      errors.push("Remove duplicate connections between the same nodes.");
      continue;
    }
    seenConnections.add(key);
    outgoing.get(connection.source)?.push(connection.target);
    incomingCount.set(connection.target, (incomingCount.get(connection.target) ?? 0) + 1);
  }

  if (triggerNodes.length === 1 && (incomingCount.get(triggerNodes[0].id) ?? 0) > 0) {
    errors.push("The manual trigger must be the first node and cannot have an incoming connection.");
  }

  const pendingIncoming = new Map(incomingCount);
  const ready = nodes.filter((node) => pendingIncoming.get(node.id) === 0).map((node) => node.id);
  let orderedCount = 0;
  while (ready.length) {
    const nodeId = ready.shift();
    if (!nodeId) continue;
    orderedCount += 1;
    for (const target of outgoing.get(nodeId) ?? []) {
      const nextCount = (pendingIncoming.get(target) ?? 0) - 1;
      pendingIncoming.set(target, nextCount);
      if (nextCount === 0) ready.push(target);
    }
  }
  if (orderedCount !== nodes.length) errors.push("Connections contain a cycle. Remove an edge to make the flow executable.");

  if (triggerNodes.length === 1) {
    const reachable = new Set<string>([triggerNodes[0].id]);
    const pending = [triggerNodes[0].id];
    while (pending.length) {
      const current = pending.shift();
      if (!current) continue;
      for (const target of outgoing.get(current) ?? []) {
        if (!reachable.has(target)) {
          reachable.add(target);
          pending.push(target);
        }
      }
    }
    if (reachable.size !== nodes.length) errors.push("Connect every node to the manual trigger before running.");
  }

  return { errors: [...new Set(errors)], isValid: errors.length === 0 };
}

export default function WorkflowEditorPage() {
  const params = useParams<{ workflowId: string }>();
  const { accessToken } = useAuth();
  const canvasRef = useRef<HTMLDivElement>(null);
  const nodeDrag = useRef<NodeDrag | null>(null);
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [definition, setDefinition] = useState<WorkflowDefinition>(emptyDefinition);
  const [versions, setVersions] = useState<{ id: string; version_number: number; created_at: string }[]>([]);
  const [connections, setConnections] = useState<WorkspaceConnection[]>([]);
  const [runnableNodeTypeList, setRunnableNodeTypeList] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [latestExecutionId, setLatestExecutionId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const [adding, setAdding] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [connectionSourceId, setConnectionSourceId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [name, setName] = useState("");
  const [loadAttempt, setLoadAttempt] = useState(0);

  useEffect(() => {
    if (!accessToken || !params.workflowId) return;
    let active = true;
    Promise.all([
      apiRequest<Workflow>(`/workflows/${params.workflowId}`, accessToken),
      apiRequest<typeof versions>(`/workflows/${params.workflowId}/versions`, accessToken),
    ]).then(([item, history]) => {
      if (!active) return;
      setWorkflow(item);
      setName(item.name);
      setDefinition(normalizeWorkflowDefinition(item.current_version?.definition));
      setVersions(history);
      void Promise.allSettled([
        apiRequest<ConnectionsResponse>(`/integrations/connections?workspace_id=${encodeURIComponent(item.workspace_id)}`, accessToken),
        apiRequest<ProviderCatalogEntry[]>("/integrations/catalog", accessToken),
      ]).then(([connectionResult, catalogResult]) => {
        if (!active) return;
        setConnections(connectionResult.status === "fulfilled" ? connectionResult.value.connections : []);
        setRunnableNodeTypeList(catalogResult.status === "fulfilled"
          ? catalogResult.value.filter((provider) => provider.workflow_ready).flatMap((provider) => provider.runnable_operations.map((operation) => operation.type))
          : []);
      });
    }).catch((requestError: unknown) => {
      if (active) setError(requestError instanceof Error ? requestError.message : "Could not load this workflow.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [accessToken, params.workflowId, loadAttempt]);

  const trigger = useMemo(() => definition.nodes.find((node) => node.type.startsWith("trigger.")), [definition.nodes]);
  const selectedNode = useMemo(() => definition.nodes.find((node) => node.id === selectedNodeId), [definition.nodes, selectedNodeId]);
  const runnableNodeTypes = useMemo(() => new Set(runnableNodeTypeList), [runnableNodeTypeList]);
  const validation = useMemo(() => validateDefinition(definition, connections, runnableNodeTypes), [definition, connections, runnableNodeTypes]);
  const nodesById = useMemo(() => new Map(definition.nodes.map((node) => [node.id, node])), [definition.nodes]);
  const normalizedSearch = searchQuery.trim().toLowerCase();
  const visibleTriggers = triggerCatalog.filter((node) => !normalizedSearch || `${node.title} ${node.description}`.toLowerCase().includes(normalizedSearch));
  const visibleActions = nodeCatalog.filter((node) => (!node.provider || runnableNodeTypes.has(node.type)) && (!normalizedSearch || `${node.title} ${node.group} ${node.description}`.toLowerCase().includes(normalizedSearch)));
  const hasUnsavedChanges = workflow !== null && (
    workflow.name !== name ||
    JSON.stringify(normalizeWorkflowDefinition(workflow.current_version?.definition)) !== JSON.stringify(definition)
  );
  const selectedProvider = selectedNode ? providerNodeByType.get(selectedNode.type) : undefined;
  const selectedProviderConnections = selectedProvider
    ? connections.filter((connection) => connection.provider === selectedProvider.provider && connection.nango_integration_id)
    : [];
  const runnableProviderNames = [...new Set(providerNodeCatalog.filter((node) => runnableNodeTypes.has(node.type)).map((node) => node.group))];

  async function saveWorkflow() {
    if (!accessToken || !workflow) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      await apiRequest<Workflow>(`/workflows/${workflow.id}`, accessToken, {
        method: "PATCH",
        body: JSON.stringify({ name: name.trim() }),
      });
      await apiRequest(`/workflows/${workflow.id}/versions`, accessToken, {
        method: "POST",
        body: JSON.stringify(definition),
      });
      const [savedWorkflow, history] = await Promise.all([
        apiRequest<Workflow>(`/workflows/${workflow.id}`, accessToken),
        apiRequest<typeof versions>(`/workflows/${workflow.id}/versions`, accessToken),
      ]);
      setWorkflow(savedWorkflow);
      setName(savedWorkflow.name);
      setDefinition(normalizeWorkflowDefinition(savedWorkflow.current_version?.definition ?? definition));
      setNotice("Saved as a new workflow version.");
      setLatestExecutionId(null);
      setVersions(history);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save this workflow.");
    } finally {
      setSaving(false);
    }
  }

  async function runWorkflow() {
    if (!accessToken || !workflow || hasUnsavedChanges || !validation.isValid || !workflow.current_version_id) return;
    setRunning(true);
    setError("");
    setNotice("");
    setLatestExecutionId(null);
    try {
      const execution = await apiRequest<{ id: string; status: string }>(`/workflows/${workflow.id}/execute`, accessToken, {
        method: "POST",
      });
      setLatestExecutionId(execution.id);
      setNotice(`Run ${execution.id.slice(0, 8)} is queued.`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not queue this run.");
    } finally {
      setRunning(false);
    }
  }

  function addNode(type: string, title: string, position?: { x: number; y: number }) {
    if (definition.nodes.length >= 100) {
      setError("A workflow can contain at most 100 nodes.");
      return;
    }
    const connectedTargets = new Set(definition.connections.map((connection) => connection.source));
    const previousNode = [...definition.nodes].reverse().find((node) => !connectedTargets.has(node.id));
    const x = position?.x ?? (previousNode ? previousNode.position_x + 310 : 140 + definition.nodes.length * 40);
    const y = position?.y ?? (previousNode ? previousNode.position_y : 160 + definition.nodes.length * 72);
    const newNode: WorkflowNode = {
      id: crypto.randomUUID(),
      type,
      config: {
        label: title,
        ...(type === "action.set" ? { value: "" } : {}),
        ...(type === "action.google_sheets.append_row" ? { connection_record_id: "", spreadsheet_id: "", range: "Sheet1!A1", values: [""] } : {}),
        ...(type === "action.slack.send_message" ? { connection_record_id: "", channel: "", text: "" } : {}),
      },
      position_x: Math.max(24, Math.min(canvasWidth - nodeWidth - 24, x)),
      position_y: Math.max(24, Math.min(canvasHeight - nodeHeight - 24, y)),
    };
    setDefinition((current) => ({
      nodes: [...current.nodes, newNode],
      connections: type === "trigger.manual" || !previousNode
        ? current.connections
        : [...current.connections, { source: previousNode.id, target: newNode.id }],
    }));
    setSelectedNodeId(newNode.id);
    setConnectionSourceId(null);
    setAdding(false);
    setError("");
    setNotice("");
  }

  function updateSelectedNode(key: string, value: unknown) {
    if (!selectedNode) return;
    setDefinition((current) => ({
      ...current,
      nodes: current.nodes.map((node) => node.id === selectedNode.id
        ? { ...node, config: { ...node.config, [key]: value } }
        : node),
    }));
    setNotice("");
  }

  function selectNode(nodeId: string) {
    if (connectionSourceId) {
      if (connectionSourceId === nodeId) {
        setNotice("Choose a different node to complete this connection.");
        return;
      }
      const alreadyConnected = definition.connections.some((connection) => connection.source === connectionSourceId && connection.target === nodeId);
      if (alreadyConnected) {
        setNotice("Those nodes are already connected.");
        setConnectionSourceId(null);
        return;
      }
      setDefinition((current) => ({
        ...current,
        connections: [...current.connections, { source: connectionSourceId, target: nodeId }],
      }));
      setNotice("Nodes connected. Save a version to keep this change.");
      setConnectionSourceId(null);
    }
    setSelectedNodeId(nodeId);
  }

  function removeSelectedNode() {
    if (!selectedNode) return;
    const removedId = selectedNode.id;
    setDefinition((current) => ({
      nodes: current.nodes.filter((node) => node.id !== removedId),
      connections: current.connections.filter((connection) => connection.source !== removedId && connection.target !== removedId),
    }));
    setSelectedNodeId(null);
    setConnectionSourceId(null);
    setNotice("Node removed. Save a version to keep this change.");
  }

  function moveNode(id: string, x: number, y: number) {
    const nextX = Math.max(24, Math.min(canvasWidth - nodeWidth - 24, Math.round(x / 10) * 10));
    const nextY = Math.max(24, Math.min(canvasHeight - nodeHeight - 24, Math.round(y / 10) * 10));
    setDefinition((current) => ({
      ...current,
      nodes: current.nodes.map((node) => node.id === id ? { ...node, position_x: nextX, position_y: nextY } : node),
    }));
  }

  function startMovingNode(event: PointerEvent<HTMLButtonElement>, node: WorkflowNode) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture(event.pointerId);
    nodeDrag.current = {
      id: node.id,
      pointerId: event.pointerId,
      clientX: event.clientX,
      clientY: event.clientY,
      x: node.position_x,
      y: node.position_y,
    };
  }

  function moveDraggedNode(event: PointerEvent<HTMLButtonElement>) {
    const drag = nodeDrag.current;
    if (!drag || drag.pointerId !== event.pointerId) return;
    moveNode(drag.id, drag.x + event.clientX - drag.clientX, drag.y + event.clientY - drag.clientY);
  }

  function stopMovingNode(event: PointerEvent<HTMLButtonElement>) {
    if (nodeDrag.current?.pointerId === event.pointerId) nodeDrag.current = null;
  }

  function moveNodeWithKeyboard(event: KeyboardEvent<HTMLButtonElement>, node: WorkflowNode) {
    const offsets: Record<string, [number, number]> = {
      ArrowUp: [0, -20],
      ArrowDown: [0, 20],
      ArrowLeft: [-20, 0],
      ArrowRight: [20, 0],
    };
    const offset = offsets[event.key];
    if (!offset) return;
    event.preventDefault();
    moveNode(node.id, node.position_x + offset[0], node.position_y + offset[1]);
  }

  function startDraggingNode(event: DragEvent<HTMLButtonElement>, type: string) {
    event.dataTransfer.setData("application/x-sturdy-node", type);
    event.dataTransfer.effectAllowed = "copy";
  }

  function dropNode(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const type = event.dataTransfer.getData("application/x-sturdy-node");
    const option = [
      ...triggerCatalog.map((node) => ({ type: node.type, title: "When I run this" })),
      ...nodeCatalog,
    ].find((candidate) => candidate.type === type);
    const plane = canvasRef.current;
    const bounds = plane?.getBoundingClientRect();
    if (option && bounds) {
      addNode(option.type, option.title, { x: event.clientX - bounds.left, y: event.clientY - bounds.top });
    }
  }

  if (loading) return <div className="editor-loading" role="status">Opening workflow…</div>;
  if (!workflow) return <section className="editor-unavailable"><Link className="back-link" href="/workflows">← Workflows</Link><div className="empty-glyph" aria-hidden="true">◇</div><h1>We couldn’t open this workflow</h1><p>{error || "The workflow may have been removed or you may not have access to it."}</p><button className="button button-secondary" type="button" onClick={() => { setError(""); setLoading(true); setLoadAttempt((attempt) => attempt + 1); }}>Try again</button></section>;

  const runDisabled = running || saving || hasUnsavedChanges || !validation.isValid || !workflow.current_version_id;

  return <div className="editor-page">
    <header className="editor-toolbar">
      <Link className="back-link" href="/workflows"><span aria-hidden="true">←</span> Workflows</Link>
      <div className="editor-title"><input aria-label="Workflow name" value={name} onChange={(event) => setName(event.target.value)} /><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></div>
      <div className="editor-actions">
        <button className="button button-secondary button-compact" type="button" onClick={() => { setSelectedNodeId(null); setAdding(true); }}>＋ Add node</button>
        <button className="button button-secondary button-compact" type="button" onClick={runWorkflow} disabled={runDisabled} title={hasUnsavedChanges ? "Save your changes before running." : !validation.isValid ? "Fix graph issues before running." : !workflow.current_version_id ? "Save a version before running." : "Run this saved version."}>{running ? "Queueing…" : "▶ Run saved version"}</button>
        <button className="button button-primary button-compact" type="button" onClick={saveWorkflow} disabled={saving || !hasUnsavedChanges}>{saving ? "Saving…" : "Save version"}</button>
      </div>
    </header>
    {(error || notice) && <div className={error ? "inline-alert editor-alert" : "inline-success editor-alert"} role={error ? "alert" : "status"}>{error || notice}{latestExecutionId && <Link href={`/history/${latestExecutionId}`}>View run details <span aria-hidden="true">↗</span></Link>}</div>}
    <div className="editor-layout">
      <section className="canvas-stage" aria-label="Workflow canvas">
        <div className="canvas-toolbar"><div><strong>Workflow canvas</strong><span>Version {workflow.current_version?.version_number ?? versions[0]?.version_number ?? "Draft"}</span></div><button className="canvas-fit-button" type="button" onClick={() => canvasRef.current?.scrollTo({ left: 0, top: 0, behavior: "smooth" })}>Fit canvas</button></div>
        <div className="editor-canvas" onDragOver={(event) => event.preventDefault()} onDrop={dropNode}>
          <div className="canvas-plane" ref={canvasRef}>
            <div className="canvas-grid" aria-hidden="true" />
            <svg className="workflow-connections" viewBox={`0 0 ${canvasWidth} ${canvasHeight}`} aria-hidden="true">
              <defs><marker id="workflow-arrow" markerWidth="10" markerHeight="10" refX="8" refY="5" orient="auto"><path d="M0 0 10 5 0 10z" /></marker></defs>
              {definition.connections.map((connection, index) => {
                const source = nodesById.get(connection.source);
                const target = nodesById.get(connection.target);
                if (!source || !target) return null;
                const forward = target.position_x >= source.position_x;
                const direction = forward ? 1 : -1;
                const startX = source.position_x + (forward ? nodeWidth : 0);
                const endX = target.position_x + (forward ? 0 : nodeWidth);
                const startY = source.position_y + nodeHeight / 2;
                const endY = target.position_y + nodeHeight / 2;
                const bend = Math.max(56, Math.abs(endX - startX) * 0.42);
                return <path className="workflow-connection" d={`M ${startX} ${startY} C ${startX + bend * direction} ${startY}, ${endX - bend * direction} ${endY}, ${endX} ${endY}`} markerEnd="url(#workflow-arrow)" key={`${connection.source}-${connection.target}-${index}`} />;
              })}
            </svg>
            {connectionSourceId && <div className="connection-banner" role="status">Choose a node to connect from <strong>{nodeLabel(nodesById.get(connectionSourceId) ?? { id: "", type: "Node", config: {}, position_x: 0, position_y: 0 })}</strong><button type="button" onClick={() => setConnectionSourceId(null)}>Cancel</button></div>}
            {definition.nodes.length ? definition.nodes.map((node) => {
              const label = nodeLabel(node);
              const supported = node.type === "trigger.manual" || node.type === "action.set" || runnableNodeTypes.has(node.type);
              return <article
                className={`editor-node ${node.type === "trigger.manual" ? "editor-node-trigger" : ""} ${selectedNodeId === node.id ? "editor-node-selected" : ""} ${connectionSourceId === node.id ? "editor-node-connection-source" : ""} ${connectionSourceId && connectionSourceId !== node.id ? "editor-node-connect-target" : ""}`}
                data-node-id={node.id}
                data-position-x={node.position_x}
                data-position-y={node.position_y}
                key={node.id}
                style={{ left: node.position_x, top: node.position_y }}
                aria-label={`${label}, ${node.type}`}
              >
                <div className="editor-node-heading">
                  <span className={`editor-node-icon ${node.type === "trigger.manual" ? "" : "editor-node-icon-action"}`} aria-hidden="true">{node.type === "trigger.manual" ? "◷" : "◇"}</span>
                  <span className="editor-node-copy"><small>{node.type === "trigger.manual" ? "TRIGGER" : "ACTION"}</small><strong>{label}</strong><span>{node.type}</span></span>
                  <span className={`node-ready-dot ${supported ? "" : "node-not-ready"}`} title={supported ? "Enabled in current runner" : "Not enabled in current runner"} />
                </div>
                <div className="editor-node-controls">
                  <button className="node-select-button" type="button" aria-pressed={selectedNodeId === node.id} onClick={() => selectNode(node.id)}>{selectedNodeId === node.id ? "Selected" : "Configure"}</button>
                  <button
                    className="node-drag-handle"
                    type="button"
                    aria-label={`Move ${label}; use arrow keys to reposition`}
                    title="Drag to move · Arrow keys to nudge"
                    onPointerDown={(event) => startMovingNode(event, node)}
                    onPointerMove={moveDraggedNode}
                    onPointerUp={stopMovingNode}
                    onPointerCancel={stopMovingNode}
                    onKeyDown={(event) => moveNodeWithKeyboard(event, node)}
                  >⠿</button>
                </div>
              </article>;
            }) : <div className="canvas-empty"><span className="empty-glyph">◇</span><h2>This workflow has no steps yet</h2><p>Start with a manual trigger, then add an action to shape the result.</p><button className="button button-primary button-compact" type="button" onClick={() => addNode("trigger.manual", "When I run this")}>Add a manual trigger</button></div>}
          </div>
        </div>
        <div className="canvas-footer"><span>{definition.nodes.length} nodes</span><span>{definition.connections.length} connections</span><span className={`canvas-readiness ${validation.isValid ? "is-ready" : "needs-work"}`}>{validation.isValid ? "Ready to run" : `${validation.errors.length} checks need attention`}</span><span className="sandbox-notice">{runnableProviderNames.length ? `${runnableProviderNames.join(" and ")} actions use restricted egress.` : "Only Manual trigger and Set a value run until restricted egress is enabled."}</span></div>
      </section>
      <aside className="builder-panel">
        {selectedNode ? <>
          <div className="builder-heading"><div><p className="section-label">Node settings</p><h2>{nodeLabel(selectedNode)}</h2></div><button className="icon-button" type="button" aria-label="Back to node library" onClick={() => setSelectedNodeId(null)}>×</button></div>
          <p className="node-type-caption">{selectedProvider?.group ?? (selectedNode.type === "trigger.manual" ? "Manual trigger" : "Core action")} <span>·</span> {supportedNodeTypes.has(selectedNode.type) && (!selectedProvider || runnableNodeTypes.has(selectedNode.type)) ? "Runnable" : "Not enabled"}</p>
          <label className="node-field">Step name<input aria-label="Step name" value={String(selectedNode.config.label ?? "")} onChange={(event) => updateSelectedNode("label", event.target.value)} /></label>
          {selectedNode.type === "action.set" && <label className="node-field">Value to return<textarea aria-label="Value to return" value={String(selectedNode.config.value ?? "")} onChange={(event) => updateSelectedNode("value", event.target.value)} placeholder="Text to pass to the next step" rows={4} /></label>}
          {selectedProvider && <>
            <label className="node-field">Connected account<select aria-label="Connected account" value={String(selectedNode.config.connection_record_id ?? "")} onChange={(event) => updateSelectedNode("connection_record_id", event.target.value)}>
              <option value="">Select a connected account</option>
              {selectedProviderConnections.map((connection) => <option value={connection.id} key={connection.id}>Connected {new Date(connection.created_at).toLocaleDateString()}</option>)}
            </select></label>
            {!selectedProviderConnections.length && <p className="node-connection-help">No {selectedProvider.group} account is connected. <Link href="/integrations">Connect an account</Link>.</p>}
            {selectedNode.type === "action.google_sheets.append_row" && <>
              <label className="node-field">Spreadsheet ID<input aria-label="Spreadsheet ID" value={String(selectedNode.config.spreadsheet_id ?? "")} onChange={(event) => updateSelectedNode("spreadsheet_id", event.target.value)} placeholder="Spreadsheet ID from its URL" /></label>
              <label className="node-field">Cell range<input aria-label="Cell range" value={String(selectedNode.config.range ?? "")} onChange={(event) => updateSelectedNode("range", event.target.value)} placeholder="Sheet1!A1" /></label>
              <label className="node-field">Row values<textarea aria-label="Row values" value={Array.isArray(selectedNode.config.values) ? selectedNode.config.values.map((value) => String(value ?? "")).join("\n") : ""} onChange={(event) => updateSelectedNode("values", event.target.value.split(/\r?\n/))} placeholder="One cell value per line" rows={4} /></label>
            </>}
            {selectedNode.type === "action.slack.send_message" && <>
              <label className="node-field">Slack channel ID<input aria-label="Slack channel ID" value={String(selectedNode.config.channel ?? "")} onChange={(event) => updateSelectedNode("channel", event.target.value)} placeholder="C0123456789" /></label>
              <label className="node-field">Message<textarea aria-label="Slack message" value={String(selectedNode.config.text ?? "")} onChange={(event) => updateSelectedNode("text", event.target.value)} placeholder="Message to post" rows={4} /></label>
            </>}
          </>}
          <div className="node-inspector-actions">
            <button className="button button-secondary button-compact" type="button" onClick={() => { setConnectionSourceId(selectedNode.id); setNotice(""); }}>Connect from this node</button>
            <button className="button button-danger-quiet button-compact" type="button" onClick={removeSelectedNode}>Delete node</button>
          </div>
          <p className="muted-copy">Provider credentials are never stored in node settings. Only operations listed as runnable are offered here.</p>
        </> : <>
          <div className="builder-heading"><div><p className="section-label">Build</p><h2>Node library</h2></div><span className="runnable-tag">{runnableNodeTypes.size + 2} runnable</span></div>
          <label className="node-search"><span aria-hidden="true">⌕</span><input aria-label="Search nodes" placeholder="Search nodes" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} /></label>
          {!runnableNodeTypes.size && <p className="builder-hint">Google Sheets and Slack actions appear after Nango and restricted egress are configured.</p>}
          {visibleTriggers.length > 0 && <><p className="catalog-label">Triggers</p>{visibleTriggers.map((node) => <button className="catalog-item" type="button" draggable onDragStart={(event) => startDraggingNode(event, node.type)} key={node.type} onClick={() => addNode(node.type, node.type === "trigger.manual" ? "When I run this" : "Incoming webhook")}><span className="catalog-icon">{node.type === "trigger.manual" ? "◷" : "⌁"}</span><span><strong>{node.title}</strong><small>{node.description}</small></span><span>＋</span></button>)}</>}
          {visibleActions.length > 0 && <><p className="catalog-label">Actions</p>{visibleActions.map((node) => <button className="catalog-item" type="button" draggable onDragStart={(event) => startDraggingNode(event, node.type)} key={node.type} onClick={() => addNode(node.type, node.title)}><span className="catalog-icon">◇</span><span><strong>{node.title}</strong><small>{node.description}</small></span><span>＋</span></button>)}</>}
          {!visibleTriggers.length && !visibleActions.length && <p className="muted-copy">No nodes match that search.</p>}
          <div className="version-panel"><p className="catalog-label">Version history</p>{versions.length ? versions.slice(0, 4).map((version) => <div className="version-row" key={version.id}><span>Version {version.version_number}</span><small>{new Date(version.created_at).toLocaleDateString()}</small></div>) : <p className="muted-copy">Your first save creates a version.</p>}</div>
          {adding && <div className="builder-hint" role="status">Choose a runnable operation, or drag it onto the canvas.</div>}
        </>}
        <section className={`graph-validation ${validation.isValid ? "graph-valid" : "graph-invalid"}`} aria-label="Graph validation">
          <div><span className="validation-mark" aria-hidden="true">{validation.isValid ? "✓" : "!"}</span><strong>{validation.isValid ? "Graph is executable" : "Check this graph"}</strong></div>
          {validation.isValid ? <p>One manual trigger starts a connected flow. Save a version before running it.</p> : <ul>{validation.errors.map((message) => <li key={message}>{message}</li>)}</ul>}
        </section>
        {trigger && <span className="visually-hidden">Trigger node: {nodeLabel(trigger)}</span>}
      </aside>
    </div>
  </div>;
}