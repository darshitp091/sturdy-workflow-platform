"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import type { DragEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type Workflow, type WorkflowDefinition, type WorkflowNode } from "@/lib/api";

const nodeCatalog = [
  { type: "action.set", title: "Set a value", group: "Core" },
];
const triggerCatalog = [
  { type: "trigger.manual", title: "Manual trigger", description: "Start a run by hand" },
];

const emptyDefinition: WorkflowDefinition = { nodes: [], connections: [] };

export default function WorkflowEditorPage() {
  const params = useParams<{ workflowId: string }>();
  const { accessToken } = useAuth();
  const [workflow, setWorkflow] = useState<Workflow | null>(null);
  const [definition, setDefinition] = useState<WorkflowDefinition>(emptyDefinition);
  const [versions, setVersions] = useState<{ id: string; version_number: number; created_at: string }[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const [adding, setAdding] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [name, setName] = useState("");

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
      setDefinition(item.current_version?.definition ?? emptyDefinition);
      setVersions(history);
    }).catch((requestError: unknown) => {
      if (active) setError(requestError instanceof Error ? requestError.message : "Could not load this workflow.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [accessToken, params.workflowId]);

  const trigger = useMemo(() => definition.nodes.find((node) => node.type.startsWith("trigger.")), [definition.nodes]);
  const selectedNode = useMemo(() => definition.nodes.find((node) => node.id === selectedNodeId), [definition.nodes, selectedNodeId]);
  const normalizedSearch = searchQuery.trim().toLowerCase();
  const visibleTriggers = triggerCatalog.filter((node) => !normalizedSearch || `${node.title} ${node.description}`.toLowerCase().includes(normalizedSearch));
  const visibleActions = nodeCatalog.filter((node) => !normalizedSearch || `${node.title} ${node.group}`.toLowerCase().includes(normalizedSearch));
  const hasUnsavedChanges = workflow !== null && (
    workflow.name !== name ||
    JSON.stringify(workflow.current_version?.definition ?? emptyDefinition) !== JSON.stringify(definition)
  );

  async function saveWorkflow() {
    if (!accessToken || !workflow) return;
    setSaving(true);
    setError("");
    setNotice("");
    try {
      await apiRequest<Workflow>(`/workflows/${workflow.id}`, accessToken, {
        method: "PATCH",
        body: JSON.stringify({ name }),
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
      setDefinition(savedWorkflow.current_version?.definition ?? definition);
      setNotice("Saved as a new workflow version.");
      setVersions(history);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not save this workflow.");
    } finally {
      setSaving(false);
    }
  }

  async function runWorkflow() {
    if (!accessToken || !workflow || hasUnsavedChanges) return;
    setRunning(true);
    setError("");
    setNotice("");
    try {
      const execution = await apiRequest<{ id: string; status: string }>(`/workflows/${workflow.id}/execute`, accessToken, {
        method: "POST",
      });
      setNotice(`Run ${execution.id.slice(0, 8)} is queued. Follow its progress in run history.`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Could not queue this run.");
    } finally {
      setRunning(false);
    }
  }

  function addNode(type: string, title: string) {
    const newNode: WorkflowNode = {
      id: crypto.randomUUID(),
      type,
      config: { label: title, ...(type === "action.set" ? { value: "" } : {}) },
      position_x: 180 + definition.nodes.length * 220,
      position_y: 120,
    };
    setDefinition((current) => ({
      nodes: [...current.nodes, newNode],
      connections: current.nodes.length ? [...current.connections, { source: current.nodes[current.nodes.length - 1].id, target: newNode.id }] : current.connections,
    }));
    setSelectedNodeId(newNode.id);
    setAdding(false);
  }

  function updateSelectedNode(key: string, value: string) {
    if (!selectedNode) return;
    setDefinition((current) => ({
      ...current,
      nodes: current.nodes.map((node) => node.id === selectedNode.id
        ? { ...node, config: { ...node.config, [key]: value } }
        : node),
    }));
  }

  function startDraggingNode(event: DragEvent<HTMLButtonElement>, type: string) {
    event.dataTransfer.setData("application/x-sturdy-node", type);
    event.dataTransfer.effectAllowed = "copy";
  }

  function dropNode(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const type = event.dataTransfer.getData("application/x-sturdy-node");
    const option = [
      { type: "trigger.manual", title: "When I run this" },
      ...nodeCatalog,
    ].find((candidate) => candidate.type === type);
    if (option) addNode(option.type, option.title);
  }

  if (loading) return <div className="loading-line">Opening workflow…</div>;
  if (!workflow) return <div className="inline-alert" role="alert">{error || "Workflow not found."}</div>;

  return <div className="editor-page">
    <header className="editor-toolbar">
      <Link className="back-link" href="/workflows"><span aria-hidden="true">←</span> Workflows</Link>
      <div className="editor-title"><input aria-label="Workflow name" value={name} onChange={(event) => setName(event.target.value)} /><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></div>
      <div className="editor-actions"><button className="button button-secondary button-compact" type="button" onClick={() => setAdding((value) => !value)}>＋ Add node</button><button className="button button-secondary button-compact" type="button" onClick={runWorkflow} disabled={running || saving || hasUnsavedChanges || !workflow.current_version_id} title={hasUnsavedChanges ? "Save your changes before running." : "Run this saved version."}>{running ? "Queueing…" : "▶ Run"}</button><button className="button button-primary button-compact" type="button" onClick={saveWorkflow} disabled={saving || !hasUnsavedChanges}>{saving ? "Saving…" : "Save version"}</button></div>
    </header>
    {(error || notice) && <div className={error ? "inline-alert editor-alert" : "inline-success editor-alert"} role={error ? "alert" : "status"}>{error || notice}</div>}
    <div className="editor-layout">
      <section className="canvas-stage" aria-label="Workflow canvas">
        <div className="canvas-toolbar"><span>Canvas <small>·</small> Version {versions[0]?.version_number ?? 1}</span><span>100%</span></div>
        <div className="editor-canvas" onDragOver={(event) => event.preventDefault()} onDrop={dropNode}>
          <div className="canvas-grid" aria-hidden="true" />
          {definition.nodes.length ? <div className="node-flow">
            {definition.nodes.map((node, index) => {
              const label = typeof node.config.label === "string" ? node.config.label : node.type;
              return <div className="editor-node-wrap" key={node.id}>
                <button className={`editor-node ${node.type.startsWith("trigger.") ? "editor-node-trigger" : ""} ${selectedNodeId === node.id ? "editor-node-selected" : ""}`} type="button" aria-pressed={selectedNodeId === node.id} onClick={() => setSelectedNodeId(node.id)}>
                  <div className="editor-node-icon">{node.type.startsWith("trigger.") ? "◷" : node.type.includes("ai") ? "✦" : "◇"}</div>
                  <div className="editor-node-copy"><small>{node.type.startsWith("trigger.") ? "TRIGGER" : node.type.split(".")[0].toUpperCase()}</small><strong>{label}</strong><span>{node.type}</span></div>
                  <span className="node-ready-dot" />
                </button>
                {index < definition.nodes.length - 1 && <div className="node-connector" aria-hidden="true"><span /></div>}
              </div>;
            })}
            <button type="button" className="add-node-point" onClick={() => setAdding(true)}>＋ Add next step</button>
          </div> : <div className="canvas-empty"><span className="empty-glyph">◇</span><h2>This workflow has no nodes yet</h2><button className="button button-secondary" type="button" onClick={() => addNode("trigger.manual", "When I run this")}>Add a manual trigger</button></div>}
        </div>
        <div className="canvas-footer"><span>{definition.nodes.length} nodes</span><span>{definition.connections.length} connections</span><span className="sandbox-notice">Only manual triggers and Set a value run in the current sandbox build.</span></div>
      </section>
      <aside className="builder-panel">
        {selectedNode ? <>
          <div className="builder-heading"><div><p className="section-label">Configure node</p><h2>{selectedNode.type}</h2></div><button className="icon-button" type="button" aria-label="Back to node library" onClick={() => setSelectedNodeId(null)}>←</button></div>
          <label className="node-field">Node name<input value={String(selectedNode.config.label ?? "")} onChange={(event) => updateSelectedNode("label", event.target.value)} /></label>
          {selectedNode.type === "action.set" && <label className="node-field">Value<input value={String(selectedNode.config.value ?? "")} onChange={(event) => updateSelectedNode("value", event.target.value)} placeholder="Text to pass to the next step" /></label>}
          {selectedNode.type === "action.http" && <label className="node-field">Request URL<input type="url" value={String(selectedNode.config.url ?? "")} onChange={(event) => updateSelectedNode("url", event.target.value)} placeholder="https://api.example.com" /></label>}
          <p className="muted-copy">Credentials are managed separately and cannot be stored in this node’s configuration.</p>
          <button className="button button-secondary button-compact" type="button" onClick={() => setSelectedNodeId(null)}>Back to node library</button>
        </> : <>
          <div className="builder-heading"><div><p className="section-label">Build</p><h2>Node library</h2></div></div>
          <label className="node-search"><span aria-hidden="true">⌕</span><input aria-label="Search nodes" placeholder="Search nodes" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} /></label>
          {visibleTriggers.length > 0 && <><p className="catalog-label">Triggers</p>{visibleTriggers.map((node) => <button className="catalog-item" type="button" draggable onDragStart={(event) => startDraggingNode(event, node.type)} key={node.type} onClick={() => addNode(node.type, node.type === "trigger.manual" ? "When I run this" : "Incoming webhook")}><span className="catalog-icon">{node.type === "trigger.manual" ? "◷" : "⌁"}</span><span><strong>{node.title}</strong><small>{node.description}</small></span><span>＋</span></button>)}</>}
          {visibleActions.length > 0 && <><p className="catalog-label">Actions</p>{visibleActions.map((node) => <button className="catalog-item" type="button" draggable onDragStart={(event) => startDraggingNode(event, node.type)} key={node.type} onClick={() => addNode(node.type, node.title)}><span className="catalog-icon">{node.type.includes("ai") ? "✦" : "◇"}</span><span><strong>{node.title}</strong><small>{node.group}</small></span><span>＋</span></button>)}</>}
          {!visibleTriggers.length && !visibleActions.length && <p className="muted-copy">No nodes match that search.</p>}
          <div className="version-panel"><p className="catalog-label">Version history</p>{versions.length ? versions.slice(0, 4).map((version) => <div className="version-row" key={version.id}><span>Version {version.version_number}</span><small>{new Date(version.created_at).toLocaleDateString()}</small></div>) : <p className="muted-copy">Your first save creates a version.</p>}</div>
          {adding && <div className="builder-hint" role="status">Choose or drag a node onto the canvas.</div>}
        </>}
        {trigger && <span className="visually-hidden">Trigger node: {String(trigger.config.label ?? trigger.type)}</span>}
      </aside>
    </div>
  </div>;
}