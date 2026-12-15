"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useDeferredValue, useEffect, useMemo, useRef, useState } from "react";
import type { DragEvent, KeyboardEvent, PointerEvent } from "react";

import { useAuth } from "@/components/auth-provider";
import { ProviderLogo } from "@/components/provider-logo";
import { apiRequest, normalizeWorkflowDefinition, type Execution, type ExecutionStep, type ProviderCatalogEntry, type Workflow, type WorkflowDefinition, type WorkflowNode } from "@/lib/api";
import { matchesNodeSearch, nodeCategories, suggestNodeSearch, workflowNodeCatalog, type NodeAvailability, type NodeCategory, type WorkflowNodeCatalogItem } from "@/lib/workflow-node-catalog";

const emptyDefinition: WorkflowDefinition = { nodes: [], connections: [] };
const canvasWidth = 1480;
const canvasHeight = 900;
const nodeWidth = 244;
const nodeHeight = 112;
const coreNodeTypes = new Set(["trigger.manual", "action.set"]);
const appNodeTemplates = new Map(workflowNodeCatalog.filter((node) => node.category === "Apps").map((node) => [node.type, node]));
const nonAppNodeCatalog = workflowNodeCatalog.filter((node) => node.category !== "Apps");
const availabilityLabel: Record<NodeAvailability, string> = {
  live: "Live",
  needs_connection: "Needs connection",
  coming_soon: "Coming soon",
};

type ValidationResult = { errors: string[]; isValid: boolean };
type NodeDrag = { id: string; pointerId: number; clientX: number; clientY: number; x: number; y: number };
type WorkspaceConnection = { id: string; provider: string; nango_integration_id: string | null; created_at: string };
type ConnectionsResponse = { connections: WorkspaceConnection[]; can_manage: boolean };
type EditorPanelTab = "build" | "history";

function buildWorkflowCatalog(providers: ProviderCatalogEntry[]): WorkflowNodeCatalogItem[] {
  const appNodes = providers.filter((provider) => provider.connectable).flatMap((provider) => {
    const registeredOperations = provider.registered_operations ?? provider.runnable_operations;
    const searchTerms = [
      provider.provider,
      ...provider.categories,
      provider.auth_mode,
      ...provider.integrations.map((integration) => integration.display_name),
    ];
    const providerDetails = {
      provider: provider.provider,
      logoUrl: provider.logo_url,
      searchTerms,
      nangoProviderAvailable: true,
      nangoConnectable: true,
      nangoIntegrationCount: provider.integrations.length,
      authMode: provider.auth_mode,
    };

    if (!registeredOperations.length) {
      return [{
        type: `connector.${provider.provider}`,
        title: provider.display_name,
        category: "Apps" as const,
        description: `Connect ${provider.display_name} through Nango. Sturdy has no runnable workflow steps for this app yet.`,
        icon: provider.display_name.slice(0, 1).toUpperCase() || "↗",
        availability: "needs_connection" as const,
        connectorOnly: true,
        ...providerDetails,
      }];
    }

    return registeredOperations.map((operation) => {
      const template = appNodeTemplates.get(operation.type);
      return {
        ...template,
        type: operation.type,
        title: template?.title ?? `${provider.display_name} · ${operation.title}`,
        category: "Apps" as const,
        description: template?.description ?? `Use ${operation.title} with a connected ${provider.display_name} account.`,
        icon: template?.icon ?? (provider.display_name.slice(0, 1).toUpperCase() || "↗"),
        availability: provider.workflow_ready ? "needs_connection" as const : "coming_soon" as const,
        ...providerDetails,
      };
    });
  });
  return [...nonAppNodeCatalog, ...appNodes];
}

function nodeLabel(node: WorkflowNode): string {
  if (node.type === "action.set" && node.config.label === "Set a value") return "Edit Fields";
  return typeof node.config.label === "string" && node.config.label.trim() ? node.config.label : node.type;
}

function nodeAvailability(
  item: WorkflowNodeCatalogItem,
  runnableNodeTypes: Set<string>,
  connections: WorkspaceConnection[],
): NodeAvailability {
  if (item.connectorOnly) return "needs_connection";
  if (!item.provider || !item.type.startsWith("action.")) return item.availability;
  if (!runnableNodeTypes.has(item.type)) return "coming_soon";
  return connections.some((connection) => connection.provider === item.provider && connection.nango_integration_id)
    ? "live"
    : "needs_connection";
}

function runtimeNodeStatus(step: ExecutionStep | undefined): "idle" | "running" | "succeeded" | "failed" {
  if (step?.status === "running") return "running";
  if (step?.status === "succeeded") return "succeeded";
  if (step?.status === "failed") return "failed";
  return "idle";
}

function validateDefinition(
  definition: WorkflowDefinition,
  workspaceConnections: WorkspaceConnection[],
  runnableNodeTypes: Set<string>,
  supportedTypes: Set<string>,
  providerNodeByType: Map<string, WorkflowNodeCatalogItem>,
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
  if (nodes.some((node) => !supportedTypes.has(node.type))) {
    errors.push("This workflow contains an operation that is not enabled in the current runner.");
  }
  for (const node of nodes) {
    const operation = providerNodeByType.get(node.type);
    if (!operation) continue;
    if (!runnableNodeTypes.has(node.type)) {
      errors.push(`${operation.title.split(" · ")[0]} operations are not enabled in this deployment.`);
    }
    const connectionId = node.config.connection_record_id;
    if (!workspaceConnections.some((connection) => connection.id === connectionId && connection.provider === operation.provider)) {
      errors.push(`Select a connected ${operation.title.split(" · ")[0]} account for ${nodeLabel(node)}.`);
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
  const [providerCatalog, setProviderCatalog] = useState<ProviderCatalogEntry[]>([]);
  const [providerCatalogLoaded, setProviderCatalogLoaded] = useState(false);
  const [providerCatalogError, setProviderCatalogError] = useState("");
  const [runnableNodeTypeList, setRunnableNodeTypeList] = useState<string[]>([]);
  const [executionSteps, setExecutionSteps] = useState<ExecutionStep[]>([]);
  const [executionStatus, setExecutionStatus] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [latestExecutionId, setLatestExecutionId] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [running, setRunning] = useState(false);
  const [adding, setAdding] = useState(false);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [connectionSourceId, setConnectionSourceId] = useState<string | null>(null);
  const [pendingAddSourceId, setPendingAddSourceId] = useState<string | null>(null);
  const [panelTab, setPanelTab] = useState<EditorPanelTab>("build");
  const [openCategories, setOpenCategories] = useState<Record<NodeCategory, boolean>>({
    Triggers: true,
    "Logic & Control": false,
    "Data & Transform": false,
    AI: false,
    Apps: true,
  });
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
        const providers = catalogResult.status === "fulfilled" ? catalogResult.value : [];
        setProviderCatalog(providers);
        setProviderCatalogLoaded(catalogResult.status === "fulfilled");
        setProviderCatalogError(catalogResult.status === "rejected" ? "Could not load configured Nango apps. Open Integrations to check the connection." : "");
        setRunnableNodeTypeList(providers.filter((provider) => provider.workflow_ready).flatMap((provider) => provider.runnable_operations.map((operation) => operation.type)));
      });
    }).catch((requestError: unknown) => {
      if (active) setError(requestError instanceof Error ? requestError.message : "Could not load this workflow.");
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [accessToken, params.workflowId, loadAttempt]);

  useEffect(() => {
    if (!accessToken || !latestExecutionId) return;
    let active = true;
    let terminal = false;
    let refreshing = false;
    const refresh = async () => {
      if (terminal || refreshing) return;
      refreshing = true;
      try {
        const [execution, steps] = await Promise.all([
          apiRequest<Execution>(`/executions/${latestExecutionId}`, accessToken),
          apiRequest<ExecutionStep[]>(`/executions/${latestExecutionId}/steps`, accessToken),
        ]);
        if (!active) return;
        setExecutionStatus(execution.status);
        setExecutionSteps(steps);
        terminal = ["succeeded", "failed", "cancelled"].includes(execution.status);
      } catch (requestError) {
        if (active) setError(requestError instanceof Error ? requestError.message : "Could not refresh this run.");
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
  }, [accessToken, latestExecutionId]);

  const trigger = useMemo(() => definition.nodes.find((node) => node.type.startsWith("trigger.")), [definition.nodes]);
  const selectedNode = useMemo(() => definition.nodes.find((node) => node.id === selectedNodeId), [definition.nodes, selectedNodeId]);
  const runnableNodeTypes = useMemo(() => new Set(runnableNodeTypeList), [runnableNodeTypeList]);
  const catalogNodes = useMemo(() => buildWorkflowCatalog(providerCatalog), [providerCatalog]);
  const catalogNodeByType = useMemo(() => new Map(catalogNodes.map((node) => [node.type, node])), [catalogNodes]);
  const providerNodeByType = useMemo(() => new Map(catalogNodes.filter((node) => node.provider && node.type.startsWith("action.")).map((node) => [node.type, node])), [catalogNodes]);
  const supportedNodeTypes = useMemo(() => new Set([...coreNodeTypes, ...runnableNodeTypes]), [runnableNodeTypes]);
  const validation = useMemo(() => validateDefinition(definition, connections, runnableNodeTypes, supportedNodeTypes, providerNodeByType), [definition, connections, runnableNodeTypes, supportedNodeTypes, providerNodeByType]);
  const nodesById = useMemo(() => new Map(definition.nodes.map((node) => [node.id, node])), [definition.nodes]);
  const deferredSearchQuery = useDeferredValue(searchQuery);
  const visibleCatalog = useMemo(() => catalogNodes.filter((node) =>
    !(pendingAddSourceId && node.category === "Triggers") &&
    matchesNodeSearch(node, deferredSearchQuery),
  ), [catalogNodes, pendingAddSourceId, deferredSearchQuery]);
  const searchSuggestion = useMemo(() => suggestNodeSearch(deferredSearchQuery, catalogNodes), [catalogNodes, deferredSearchQuery]);
  const hasUnsavedChanges = workflow !== null && (
    workflow.name !== name ||
    JSON.stringify(normalizeWorkflowDefinition(workflow.current_version?.definition)) !== JSON.stringify(definition)
  );
  const selectedDescriptor = selectedNode ? catalogNodeByType.get(selectedNode.type) : undefined;
  const selectedProvider = selectedNode ? providerNodeByType.get(selectedNode.type) : undefined;
  const selectedNangoProvider = selectedDescriptor?.provider
    ? providerCatalog.find((provider) => provider.provider === selectedDescriptor.provider)
    : undefined;
  const selectedAvailability = selectedDescriptor ? nodeAvailability(selectedDescriptor, runnableNodeTypes, connections) : "coming_soon";
  const selectedProviderConnections = selectedProvider
    ? connections.filter((connection) => connection.provider === selectedProvider.provider && connection.nango_integration_id)
    : [];
  const runnableProviderNames = [...new Set(catalogNodes.filter((node) => node.type.startsWith("action.") && runnableNodeTypes.has(node.type)).map((node) => node.title.split(" · ")[0]))];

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
      setExecutionStatus(null);
      setExecutionSteps([]);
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
    setExecutionStatus("queued");
    setExecutionSteps([]);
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

  function addNode(type: string, title: string, position?: { x: number; y: number }, sourceNodeId?: string | null) {
    if (type === "trigger.manual" && trigger?.type === "trigger.manual") {
      setNotice("This workflow already has a manual trigger.");
      return;
    }
    if (definition.nodes.length >= 100) {
      setError("A workflow can contain at most 100 nodes.");
      return;
    }
    const connectedTargets = new Set(definition.connections.map((connection) => connection.source));
    const previousNode = (sourceNodeId ?? pendingAddSourceId)
      ? definition.nodes.find((node) => node.id === (sourceNodeId ?? pendingAddSourceId))
      : [...definition.nodes].reverse().find((node) => !connectedTargets.has(node.id));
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
      position_x: Math.max(24, Math.min(canvasWidth - nodeWidth - 52, x)),
      position_y: Math.max(24, Math.min(canvasHeight - nodeHeight - 24, y)),
    };
    const isTrigger = type.startsWith("trigger.");
    setDefinition((current) => ({
      nodes: [...current.nodes, newNode],
      connections: isTrigger || !previousNode
        ? current.connections
        : [...current.connections, { source: previousNode.id, target: newNode.id }],
    }));
    setSelectedNodeId(newNode.id);
    setConnectionSourceId(null);
    setPendingAddSourceId(null);
    setPanelTab("build");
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
    const nextX = Math.max(24, Math.min(canvasWidth - nodeWidth - 52, Math.round(x / 10) * 10));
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

  function startDraggingNode(event: DragEvent<HTMLButtonElement>, node: WorkflowNodeCatalogItem) {
    event.dataTransfer.setData("application/x-sturdy-node", node.type);
    event.dataTransfer.effectAllowed = "copy";
  }

  function dropNode(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const type = event.dataTransfer.getData("application/x-sturdy-node");
    const option = catalogNodeByType.get(type);
    const plane = canvasRef.current;
    const bounds = plane?.getBoundingClientRect();
    if (option && bounds) {
      addNode(option.type, option.title, { x: event.clientX - bounds.left, y: event.clientY - bounds.top }, pendingAddSourceId);
    }
  }

  function openInlineAdd(nodeId: string) {
    setPendingAddSourceId(nodeId);
    setSelectedNodeId(null);
    setPanelTab("build");
    setSearchQuery("");
    setOpenCategories((current) => ({ ...current, "Logic & Control": true, "Data & Transform": true, AI: true, Apps: true }));
    setAdding(true);
    setError("");
  }

  if (loading) return <div className="editor-loading" role="status">Opening workflow…</div>;
  if (!workflow) return <section className="editor-unavailable"><Link className="back-link" href="/workflows">← Workflows</Link><div className="empty-glyph" aria-hidden="true">◇</div><h1>We couldn’t open this workflow</h1><p>{error || "The workflow may have been removed or you may not have access to it."}</p><button className="button button-secondary" type="button" onClick={() => { setError(""); setLoading(true); setLoadAttempt((attempt) => attempt + 1); }}>Try again</button></section>;

  const runDisabled = running || saving || hasUnsavedChanges || !validation.isValid || !workflow.current_version_id;

  return <div className="editor-page">
    <header className="editor-toolbar">
      <Link className="back-link" href="/workflows"><span aria-hidden="true">←</span> Workflows</Link>
      <div className="editor-title"><input aria-label="Workflow name" value={name} onChange={(event) => setName(event.target.value)} /><span className={`status-pill status-${workflow.status}`}>{workflow.status}</span></div>
      <div className="editor-actions">
        <button className="button button-secondary button-compact" type="button" onClick={() => { setSelectedNodeId(null); setPendingAddSourceId(null); setPanelTab("build"); setAdding(true); }}>＋ Add node</button>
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
              const descriptor = catalogNodeByType.get(node.type);
              const runState = runtimeNodeStatus(executionSteps.find((step) => step.node_id === node.id));
              const categoryLabel = descriptor?.category === "Triggers" ? "TRIGGER" : descriptor?.category === "Apps" ? "APP" : descriptor?.category === "AI" ? "AI" : descriptor?.category === "Logic & Control" ? "LOGIC" : "DATA";
              return <article
                className={`editor-node ${node.type === "trigger.manual" ? "editor-node-trigger" : ""} editor-node-run-${runState} ${selectedNodeId === node.id ? "editor-node-selected" : ""} ${connectionSourceId === node.id ? "editor-node-connection-source" : ""} ${connectionSourceId && connectionSourceId !== node.id ? "editor-node-connect-target" : ""}`}
                data-node-id={node.id}
                data-position-x={node.position_x}
                data-position-y={node.position_y}
                key={node.id}
                style={{ left: node.position_x, top: node.position_y }}
                aria-label={`${label}, ${node.type}`}
              >
                <div className="editor-node-heading">
                  {descriptor?.logoUrl
                    ? <ProviderLogo src={descriptor.logoUrl} name={descriptor.title} className={`editor-node-icon ${node.type === "trigger.manual" ? "" : "editor-node-icon-action"}`} />
                    : <span className={`editor-node-icon ${node.type === "trigger.manual" ? "" : "editor-node-icon-action"}`} aria-hidden="true">{descriptor?.icon ?? "◇"}</span>}
                  <span className="editor-node-copy"><small>{categoryLabel}</small><strong>{label}</strong><span>{node.type}</span></span>
                  <span className={`editor-node-state editor-node-state-${runState}`} title={`Execution state: ${runState}`}>{runState === "idle" ? "Idle" : runState === "succeeded" ? "Succeeded" : runState === "failed" ? "Failed" : "Running"}</span>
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
                <button className="node-inline-add" type="button" aria-label={`Add a step after ${label}`} title={`Add a step after ${label}`} onClick={() => openInlineAdd(node.id)}>＋</button>
              </article>;
            }) : <div className="canvas-empty"><span className="empty-glyph">◇</span><h2>This workflow has no steps yet</h2><p>Start with a manual trigger, then add an action to shape the result.</p><button className="button button-primary button-compact" type="button" onClick={() => addNode("trigger.manual", "Manual Trigger")}>Add a manual trigger</button></div>}
          </div>
        </div>
        <div className="canvas-footer"><span>{definition.nodes.length} nodes</span><span>{definition.connections.length} connections</span><span className={`canvas-readiness ${validation.isValid ? "is-ready" : "needs-work"}`}>{validation.isValid ? "Ready to run" : `${validation.errors.length} checks need attention`}</span><span className="sandbox-notice">{runnableProviderNames.length ? `${runnableProviderNames.join(" and ")} actions use restricted egress.` : "Only registered operations can run; other catalog nodes are marked Coming soon."}</span></div>
      </section>
      <aside className="builder-panel">
        <div className="builder-tabs" role="tablist" aria-label="Workflow sidebar">
          <button type="button" role="tab" aria-selected={panelTab === "build"} onClick={() => setPanelTab("build")}>Build</button>
          <button type="button" role="tab" aria-selected={panelTab === "history"} onClick={() => setPanelTab("history")}>History</button>
        </div>
        {panelTab === "history" ? <div className="history-tab-content">
          <div className="builder-heading"><div><p className="section-label">Saved changes</p><h2>Version history</h2></div><span className="history-version-count">{versions.length}</span></div>
          <div className="history-version-list">{versions.length ? versions.map((version) => <div className="version-row" key={version.id}><strong>Version {version.version_number}</strong><small>{new Date(version.created_at).toLocaleDateString()}</small></div>) : <p className="muted-copy">Your first save creates a version.</p>}</div>
          <section className={`graph-validation ${validation.isValid ? "graph-valid" : "graph-invalid"}`} aria-label="Graph validation">
            <div><span className="validation-mark" aria-hidden="true">{validation.isValid ? "✓" : "!"}</span><strong>{validation.isValid ? "Graph is executable" : "Check this graph"}</strong></div>
            {validation.isValid ? <p>One manual trigger starts a connected flow. Save a version before running it.</p> : <ul>{validation.errors.map((message) => <li key={message}>{message}</li>)}</ul>}
          </section>
          <section className="history-run-status" aria-label="Latest run status">
            <div className="history-run-heading"><div><p className="section-label">Execution</p><strong>Latest run</strong></div><span className={`status-pill status-${executionStatus ?? "idle"}`}>{executionStatus ?? "Not run yet"}</span></div>
            {latestExecutionId ? <Link className="history-run-link" href={`/history/${latestExecutionId}`}>Open run details <span aria-hidden="true">↗</span></Link> : <p className="muted-copy">Run a saved version to see execution details here.</p>}
            {executionSteps.map((step) => {
              const stepNode = step.node_id ? nodesById.get(step.node_id) : undefined;
              return <div className="history-step-row" key={step.id}><span>{stepNode ? nodeLabel(stepNode) : "Execution"}</span><span className={`execution-step-state execution-step-${step.status}`}>{step.status}</span></div>;
            })}
          </section>
        </div> : selectedNode ? <>
          <div className="builder-heading"><div><p className="section-label">Node settings</p><h2>{nodeLabel(selectedNode)}</h2></div><button className="icon-button" type="button" aria-label="Back to node library" onClick={() => setSelectedNodeId(null)}>×</button></div>
          <p className="node-type-caption">{selectedProvider?.title.split(" · ")[0] ?? selectedDescriptor?.category ?? "Workflow node"} <span>·</span> {availabilityLabel[selectedAvailability]}</p>
          <label className="node-field">Step name<input aria-label="Step name" value={nodeLabel(selectedNode)} onChange={(event) => updateSelectedNode("label", event.target.value)} /></label>
          {selectedNode.type === "action.set" && <label className="node-field">Value to return<textarea aria-label="Value to return" value={String(selectedNode.config.value ?? "")} onChange={(event) => updateSelectedNode("value", event.target.value)} placeholder="Text to pass to the next step" rows={4} /></label>}
          {selectedNode.type === "ai.model" && <>
            <label className="node-field">AI provider<select aria-label="AI provider" value={String(selectedNode.config.provider ?? "")} onChange={(event) => updateSelectedNode("provider", event.target.value)}>
              <option value="">Choose a provider</option>
              <option value="openai">OpenAI</option>
              <option value="anthropic">Anthropic</option>
              <option value="openrouter">OpenRouter</option>
              <option value="mistral">Mistral</option>
              <option value="glm">GLM</option>
              <option value="deepseek">DeepSeek</option>
            </select></label>
            {selectedNode.config.provider && <label className="node-field">Model ID<input aria-label="Model ID" value={String(selectedNode.config.model ?? "")} onChange={(event) => updateSelectedNode("model", event.target.value)} placeholder="Enter a model ID for this provider" /></label>}
          </>}
          {selectedProvider && <>
            <label className="node-field">Connected account<select aria-label="Connected account" value={String(selectedNode.config.connection_record_id ?? "")} onChange={(event) => updateSelectedNode("connection_record_id", event.target.value)}>
              <option value="">Select a connected account</option>
              {selectedProviderConnections.map((connection) => <option value={connection.id} key={connection.id}>Connected {new Date(connection.created_at).toLocaleDateString()}</option>)}
            </select></label>
            {!selectedProviderConnections.length && <p className="node-connection-help">No {selectedProvider.title.split(" · ")[0]} account is connected. <Link href="/integrations">Connect an account</Link>.</p>}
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
          {selectedDescriptor?.provider && !selectedProvider && <div className="node-app-connect-note"><p>{selectedNangoProvider?.connectable ? "This app has a configured Nango integration. Connect an account through Sturdy Integrations; unsupported operations remain unavailable." : selectedNangoProvider ? "No integration for this app is configured in the selected Nango environment yet." : providerCatalogLoaded ? "This provider is not listed in the selected Nango environment." : "Nango catalog status for this app is unavailable. Check Integrations before connecting."}</p><Link href={`/integrations?provider=${encodeURIComponent(selectedDescriptor.provider)}`}>Open Integrations <span aria-hidden="true">↗</span></Link></div>}
          {selectedAvailability === "coming_soon" && <div className="node-not-ready-note"><strong>Not available to run yet</strong><p>This node can be placed in a draft, but this operation is not enabled in the current runner.</p></div>}
          <div className="node-inspector-actions">
            <button className="button button-secondary button-compact" type="button" onClick={() => { setConnectionSourceId(selectedNode.id); setNotice(""); }}>Connect from this node</button>
            <button className="button button-danger-quiet button-compact" type="button" onClick={removeSelectedNode}>Delete node</button>
          </div>
          <p className="muted-copy">Provider credentials stay in their connection record, never in node settings.</p>
        </> : <>
          <div className="builder-heading"><div><p className="section-label">Build</p><h2>Node library</h2></div><span className="runnable-tag">{runnableNodeTypes.size + 2} runnable</span></div>
          <label className="node-search"><span aria-hidden="true">⌕</span><input aria-label="Search nodes" placeholder="Search nodes" value={searchQuery} onChange={(event) => setSearchQuery(event.target.value)} /></label>
          {pendingAddSourceId && <div className="inline-add-context" role="status"><span>Adding after <strong>{nodeLabel(nodesById.get(pendingAddSourceId) ?? { id: "", type: "Node", config: {}, position_x: 0, position_y: 0 })}</strong></span><button type="button" onClick={() => setPendingAddSourceId(null)}>Clear</button></div>}
          <Link className="ai-builder-entry" href="/workflows#ai-workflow-title"><span aria-hidden="true">✧</span><span><strong>Describe what you want built</strong><small>Ask Sturdy-v1 for a reviewable draft</small></span><span aria-hidden="true">↗</span></Link>
          <div className="catalog-status-legend" aria-label="Node availability legend">
            <span><i className="catalog-status-dot status-live" />Live</span>
            <span><i className="catalog-status-dot status-needs-connection" />Needs connection</span>
            <span><i className="catalog-status-dot status-coming-soon" />Coming soon</span>
          </div>
          {providerCatalogError && <p className="node-library-message" role="status">{providerCatalogError} <Link href="/integrations">Open Integrations</Link>.</p>}
          {!providerCatalogLoaded && !providerCatalogError && <p className="node-library-message" role="status">Loading apps configured for Sturdy…</p>}
          {searchSuggestion && visibleCatalog.length > 0 && <p className="node-search-suggestion">Showing close matches for <strong>{searchSuggestion}</strong></p>}
          <div className="node-library-list">
            {nodeCategories.map((category) => {
              const categoryNodes = visibleCatalog.filter((node) => node.category === category);
              if (!categoryNodes.length) return null;
              const categoryIcon: Record<NodeCategory, string> = { Triggers: "◷", "Logic & Control": "⑂", "Data & Transform": "◇", AI: "✳", Apps: "⌘" };
              const categoryOpen = Boolean(deferredSearchQuery.trim()) || openCategories[category];
              return <details className="node-category" key={category} open={categoryOpen} onToggle={(event) => {
                const isOpen = event.currentTarget.open;
                setOpenCategories((current) => ({ ...current, [category]: isOpen }));
              }}>
                <summary><span className="node-category-mark" aria-hidden="true">{categoryIcon[category]}</span><strong>{category}</strong><span className="node-category-count">{categoryNodes.length}</span></summary>
                {categoryOpen && <div className="node-category-items">{categoryNodes.map((node) => {
                  const availability = nodeAvailability(node, runnableNodeTypes, connections);
                  const canAdd = !node.connectorOnly && !(node.type === "trigger.manual" && trigger?.type === "trigger.manual");
                  const cardContent = <>
                    {node.logoUrl
                      ? <ProviderLogo src={node.logoUrl} name={node.title} className="catalog-icon" />
                      : <span className="catalog-icon" aria-hidden="true">{node.icon}</span>}
                    <span className="catalog-copy"><strong>{node.title}</strong><small>{node.description}</small>
                      {node.connectorOnly
                        ? <span className="catalog-availability availability-needs_connection">Open Integrations to connect</span>
                        : <span className={`catalog-availability availability-${availability}`}>{availabilityLabel[availability]}</span>}
                      {node.provider && !node.connectorOnly && node.nangoIntegrationCount ? <span className="catalog-nango-status">{node.nangoIntegrationCount} Nango setup{node.nangoIntegrationCount === 1 ? "" : "s"} · {node.authMode}</span> : null}
                      {node.provider && !node.connectorOnly && node.nangoIntegrationCount && !providerCatalog.find((provider) => provider.provider === node.provider)?.workflow_ready
                        ? <span className="catalog-nango-status">Registered operation · execution unavailable</span>
                        : null}
                    </span>
                    <span className={`catalog-add ${canAdd ? "" : "catalog-add-disabled"}`} aria-hidden="true">{node.connectorOnly ? "↗" : canAdd ? "＋" : "✓"}</span>
                  </>;
                  return node.connectorOnly
                    ? <Link className={`catalog-item catalog-item-${availability} catalog-connector-item`} href={`/integrations?provider=${encodeURIComponent(node.provider ?? "")}`} key={node.type} aria-label={`Open Integrations for ${node.title}`}>{cardContent}</Link>
                    : <button className={`catalog-item catalog-item-${availability}`} type="button" draggable={canAdd} disabled={!canAdd} onDragStart={(event) => startDraggingNode(event, node)} key={node.type} onClick={() => addNode(node.type, node.title, undefined, pendingAddSourceId)} aria-label={`${node.title}, ${availabilityLabel[availability]}${canAdd ? ", add node" : ", already added"}`}>{cardContent}</button>;
                })}</div>}
              </details>;
            })}
            {providerCatalogLoaded && !catalogNodes.some((node) => node.category === "Apps") && !searchQuery.trim() && <div className="node-library-empty"><strong>No apps are configured in Nango yet.</strong><span>Configure an integration in Nango, then refresh this catalog.</span><Link href="/integrations">Open Integrations</Link></div>}
            {!visibleCatalog.length && <div className="node-library-empty"><strong>No nodes match “{searchQuery}”.</strong><span>Try a shorter name, app, or action. Only apps configured in Nango appear here.</span><Link href="/integrations">Browse configured apps</Link></div>}
          </div>
          <p className="node-library-note">Only registered and tested operations can run. Connection-only apps link to Integrations and are not added as workflow steps.</p>
          {adding && <div className="builder-hint" role="status">Choose a node or drag it onto the canvas.</div>}
        </>}
        {trigger && <span className="visually-hidden">Trigger node: {nodeLabel(trigger)}</span>}
      </aside>
    </div>
  </div>;
}