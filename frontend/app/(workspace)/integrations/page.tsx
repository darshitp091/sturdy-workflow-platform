"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { ConnectUI } from "@nangohq/frontend/dist/connectUI.js";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type Workspace } from "@/lib/api";

type NangoIntegration = { id: string; display_name: string };
type ProviderCatalogEntry = {
  provider: string;
  display_name: string;
  categories: string[];
  auth_mode: string;
  integrations: NangoIntegration[];
  connectable: boolean;
  workflow_ready: boolean;
  runnable_operations: { type: string; title: string }[];
};
type WorkspaceConnection = {
  id: string;
  provider: string;
  nango_integration_id: string | null;
  created_at: string;
};
type ConnectionsResponse = { connections: WorkspaceConnection[]; can_manage: boolean };
type ConnectSessionResponse = { token: string; expires_at: string | null };
type NangoConnectUI = ConnectUI;

function errorMessage(error: unknown, fallback: string): string {
  return error instanceof Error ? error.message : fallback;
}

function formatAuthMode(value: string): string {
  return value.toLowerCase().replaceAll("_", " ").replace(/\b\w/g, (letter) => letter.toUpperCase());
}

export default function IntegrationsPage() {
  const { accessToken } = useAuth();
  const connectUI = useRef<NangoConnectUI | null>(null);
  const connectionCompleted = useRef(false);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [workspaceId, setWorkspaceId] = useState("");
  const [catalog, setCatalog] = useState<ProviderCatalogEntry[]>([]);
  const [connections, setConnections] = useState<WorkspaceConnection[]>([]);
  const [canManage, setCanManage] = useState(false);
  const [catalogLoading, setCatalogLoading] = useState(true);
  const [connectionLoading, setConnectionLoading] = useState(true);
  const [workspaceError, setWorkspaceError] = useState("");
  const [catalogError, setCatalogError] = useState("");
  const [connectionError, setConnectionError] = useState("");
  const [actionError, setActionError] = useState("");
  const [notice, setNotice] = useState("");
  const [connectingProvider, setConnectingProvider] = useState("");
  const [disconnectingId, setDisconnectingId] = useState("");
  const [confirmDisconnectId, setConfirmDisconnectId] = useState("");
  const [search, setSearch] = useState("");
  const [integrationSelection, setIntegrationSelection] = useState<Record<string, string>>({});
  const [catalogAttempt, setCatalogAttempt] = useState(0);
  const [connectionAttempt, setConnectionAttempt] = useState(0);

  useEffect(() => {
    return () => {
      connectUI.current?.close();
      connectUI.current = null;
    };
  }, []);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    Promise.allSettled([
      apiRequest<Workspace[]>("/workspaces", accessToken),
      apiRequest<ProviderCatalogEntry[]>("/integrations/catalog", accessToken),
    ]).then(([workspaceResult, catalogResult]) => {
      if (!active) return;
      if (workspaceResult.status === "fulfilled") {
        setWorkspaces(workspaceResult.value);
        setWorkspaceId((current) => current || workspaceResult.value[0]?.id || "");
        if (!workspaceResult.value.length) setConnectionLoading(false);
      } else {
        setWorkspaceError(errorMessage(workspaceResult.reason, "Could not load your workspaces."));
        setConnectionLoading(false);
      }
      if (catalogResult.status === "fulfilled") {
        setCatalog(catalogResult.value);
        setCatalogError("");
      } else {
        setCatalog([]);
        setCatalogError(errorMessage(catalogResult.reason, "The Nango provider catalog is unavailable."));
      }
    }).finally(() => {
      if (active) setCatalogLoading(false);
    });
    return () => { active = false; };
  }, [accessToken, catalogAttempt]);

  useEffect(() => {
    if (!accessToken || !workspaceId) return;
    let active = true;
    apiRequest<ConnectionsResponse>(`/integrations/connections?workspace_id=${encodeURIComponent(workspaceId)}`, accessToken)
      .then((response) => {
        if (!active) return;
        setConnections(response.connections);
        setCanManage(response.can_manage);
        setConnectionError("");
      }).catch((requestError: unknown) => {
        if (!active) return;
        setConnections([]);
        setCanManage(false);
        setConnectionError(errorMessage(requestError, "Could not load connected accounts."));
      }).finally(() => {
        if (active) setConnectionLoading(false);
      });
    return () => { active = false; };
  }, [accessToken, workspaceId, connectionAttempt]);

  const filteredProviders = useMemo(() => {
    const query = search.trim().toLowerCase();
    if (!query) return catalog;
    return catalog.filter((provider) => (
      `${provider.display_name} ${provider.provider} ${provider.categories.join(" ")}`.toLowerCase().includes(query)
    ));
  }, [catalog, search]);

  async function connectProvider(provider: ProviderCatalogEntry, integrationId: string) {
    if (!accessToken || !workspaceId || !canManage || !integrationId || connectingProvider) return;
    setConnectingProvider(provider.provider);
    setActionError("");
    setNotice("");
    connectionCompleted.current = false;
    let activeConnectUI: NangoConnectUI | null = null;
    try {
      const session = await apiRequest<ConnectSessionResponse>("/integrations/connect-session", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspaceId, provider: provider.provider, integration_id: integrationId }),
      });
      if (!session.token) throw new Error("Nango did not return a Connect session. Please retry.");
      activeConnectUI = new ConnectUI({
        sessionToken: session.token,
        onEvent: async (event) => {
          if (event.type === "close") {
            connectUI.current = null;
            setConnectingProvider("");
            if (!connectionCompleted.current) setNotice("Authorization was closed. No account was connected.");
          } else if (event.type === "error") {
            setActionError("Nango could not complete authorization. Close this window and start a new connection attempt.");
            setConnectingProvider("");
          } else if (event.type === "connect") {
            connectionCompleted.current = true;
            if (event.payload.providerConfigKey !== integrationId) {
              setActionError("The provider returned an unexpected integration. No connection was saved.");
              setConnectingProvider("");
              return;
            }
            try {
              await apiRequest("/integrations/connections", accessToken, {
                method: "POST",
                body: JSON.stringify({
                  workspace_id: workspaceId,
                  provider: provider.provider,
                  integration_id: integrationId,
                  connection_id: event.payload.connectionId,
                }),
              });
              setNotice(`${provider.display_name} account connected.`);
              setConnectionLoading(true);
              setConnectionAttempt((attempt) => attempt + 1);
            } catch (requestError) {
              setActionError(errorMessage(requestError, "The Nango connection could not be verified and saved."));
            } finally {
              setConnectingProvider("");
              activeConnectUI?.close();
              connectUI.current = null;
            }
          }
        },
      });
      connectUI.current = activeConnectUI;
      activeConnectUI.open();
    } catch (requestError) {
      activeConnectUI?.close();
      connectUI.current = null;
      setConnectingProvider("");
      setActionError(errorMessage(requestError, "Could not start a secure provider connection."));
    }
  }

  async function disconnectProvider(connection: WorkspaceConnection) {
    if (!accessToken || !workspaceId || !canManage || disconnectingId) return;
    setDisconnectingId(connection.id);
    setActionError("");
    setNotice("");
    try {
      await apiRequest(`/integrations/connections/${encodeURIComponent(connection.id)}?workspace_id=${encodeURIComponent(workspaceId)}`, accessToken, {
        method: "DELETE",
      });
      setNotice("Connected account removed from Nango and this workspace.");
      setConnectionLoading(true);
      setConnectionAttempt((attempt) => attempt + 1);
    } catch (requestError) {
      setActionError(errorMessage(requestError, "The connected account could not be disconnected."));
    } finally {
      setDisconnectingId("");
      setConfirmDisconnectId("");
    }
  }

  function retryCatalog() {
    setCatalogLoading(true);
    setCatalogError("");
    setWorkspaceError("");
    setCatalogAttempt((attempt) => attempt + 1);
  }

  const selectedWorkspace = workspaces.find((workspace) => workspace.id === workspaceId);

  return <div className="page-stack integrations-page" aria-busy={catalogLoading || connectionLoading}>
    <section className="page-heading-row">
      <div>
        <p className="section-label">Connected services</p>
        <h1>Integrations</h1>
        <p>Browse Nango providers and see which ones Sturdy can run today.</p>
      </div>
      <div className="integration-workspace-control">
        <label htmlFor="integration-workspace">Workspace</label>
        <select id="integration-workspace" value={workspaceId} disabled={!workspaces.length} onChange={(event) => {
          setWorkspaceId(event.target.value);
          setConnectionLoading(true);
          setConnectionError("");
          setCanManage(false);
          setConnections([]);
          setConfirmDisconnectId("");
        }}>
          {workspaces.length ? workspaces.map((workspace) => <option value={workspace.id} key={workspace.id}>{workspace.name}</option>) : <option value="">No workspace</option>}
        </select>
      </div>
    </section>

    {(actionError || notice) && <div className={actionError ? "integration-message integration-message-error" : "integration-message integration-message-success"} role={actionError ? "alert" : "status"}>{actionError || notice}</div>}
    {workspaceError && <div className="integration-message integration-message-error" role="alert">{workspaceError}</div>}
    {connectionError && <div className="integration-message integration-message-error" role="alert">{connectionError}</div>}

    {!workspaceError && !workspaces.length && !catalogLoading && <section className="integration-empty-state">
      <span className="integration-empty-mark" aria-hidden="true">◇</span>
      <h2>Create a workspace to connect services</h2>
      <p>Provider connections belong to an organization. Create a workspace first, then an owner or admin can add accounts here.</p>
    </section>}

    {!catalogLoading && catalogError && <section className="integration-setup-notice" role="status">
      <span className="integration-notice-mark" aria-hidden="true">i</span>
      <div><strong>Nango catalog is not available</strong><p>{catalogError}</p><p>Set the server-side <code>NANGO_API_KEY</code> and configure provider integrations in your Nango environment. No provider credentials are stored in the browser or workflow definitions.</p></div>
      <button className="button button-secondary button-compact" type="button" onClick={retryCatalog}>Retry</button>
    </section>}

    {canManage === false && connections.length > 0 && <p className="integration-permission-note">Only organization owners and admins can connect or disconnect accounts.</p>}
    {selectedWorkspace && catalogError && connections.length > 0 && <section className="integration-connection-fallback" aria-label="Existing connections">
      <div className="integration-section-heading"><div><h2>Connected accounts</h2><p>Accounts already linked to {selectedWorkspace.name}’s organization.</p></div></div>
      <p className="integration-fallback-copy">Nango is unavailable, so existing links are shown read-only. Restore the Nango API connection to manage them safely.</p>
      {connections.map((connection) => <div className="integration-account-row" key={connection.id}><span className="account-provider-mark">{connection.provider.slice(0, 1).toUpperCase()}</span><div><strong>{connection.provider.replaceAll("-", " ")}</strong><small>Connected {new Date(connection.created_at).toLocaleDateString()}</small></div></div>)}
    </section>}

    {catalogLoading && <div className="integration-loading" role="status">Loading Nango provider catalog…</div>}
    {!catalogLoading && !catalogError && workspaces.length > 0 && <>
      <section className="integration-summary-row" aria-label="Provider status summary">
        <span><strong>{catalog.length.toLocaleString()}</strong> providers in Nango</span>
        <span><strong>{catalog.filter((provider) => provider.connectable).length.toLocaleString()}</strong> configured for connection</span>
        <span><strong>{catalog.filter((provider) => provider.workflow_ready).length.toLocaleString()}</strong> workflow-ready in Sturdy</span>
      </section>
      <section className="integration-catalog-tools">
        <label className="integration-search"><span aria-hidden="true">⌕</span><input aria-label="Search providers" value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search Nango providers" /></label>
        <p>Authorization makes an account available; it does not mean Sturdy has implemented workflow operations for it.</p>
      </section>
      {!canManage && selectedWorkspace && <p className="integration-permission-note">Only organization owners and admins can connect or disconnect accounts. You can still browse the catalog.</p>}
      <section className="integration-grid integration-provider-grid" aria-label="Nango provider catalog">
        {filteredProviders.map((provider) => {
          const providerConnections = connections.filter((connection) => connection.provider === provider.provider);
          const integrationId = integrationSelection[provider.provider] || provider.integrations[0]?.id || "";
          return <article className="integration-card provider-card" key={provider.provider}>
            <header className="provider-card-heading">
              <span className="integration-card-icon provider-brand-mark" aria-hidden="true">{provider.display_name.slice(0, 1).toUpperCase()}</span>
              <div><strong>{provider.display_name}</strong><small>{provider.categories.slice(0, 2).join(" · ") || "Nango provider"}</small></div>
            </header>
            <div className="provider-status-list">
              <span className={`provider-status ${provider.connectable ? "provider-connectable" : "provider-catalog-only"}`}>{provider.connectable ? "Connectable" : "Catalog only"}</span>
              <span className={`provider-status ${provider.workflow_ready ? "provider-ready" : "provider-not-ready"}`}>{provider.workflow_ready ? "Workflow-ready" : "No runnable operations"}</span>
            </div>
            <p className="provider-card-description">{provider.connectable ? `${provider.integrations.length} configured ${provider.integrations.length === 1 ? "integration" : "integrations"} · ${formatAuthMode(provider.auth_mode)}` : "Available in Nango, but no matching integration is configured yet."}</p>
            {provider.workflow_ready && <p className="provider-operations">Runnable: {provider.runnable_operations.map((operation) => operation.title).join(", ")}</p>}
            {providerConnections.length > 0 && <div className="provider-connected-accounts">
              {providerConnections.map((connection) => <div className="integration-account-row" key={connection.id}>
                <span className="account-connected-dot" aria-hidden="true" />
                <div><strong>Connected account</strong><small>{new Date(connection.created_at).toLocaleDateString()}</small></div>
                {confirmDisconnectId === connection.id ? <span className="disconnect-confirm-actions"><button type="button" onClick={() => void disconnectProvider(connection)} disabled={disconnectingId === connection.id}>{disconnectingId === connection.id ? "Removing…" : "Confirm"}</button><button type="button" onClick={() => setConfirmDisconnectId("")}>Cancel</button></span> : <button className="disconnect-link" type="button" onClick={() => setConfirmDisconnectId(connection.id)} disabled={!canManage || Boolean(disconnectingId)}>Disconnect</button>}
              </div>)}
            </div>}
            {provider.connectable && canManage && <div className="provider-connect-actions">
              {provider.integrations.length > 1 && <label className="provider-integration-select"><span>App setup</span><select aria-label={`Configured integration for ${provider.display_name}`} value={integrationId} onChange={(event) => setIntegrationSelection((current) => ({ ...current, [provider.provider]: event.target.value }))}>{provider.integrations.map((integration) => <option value={integration.id} key={integration.id}>{integration.display_name}</option>)}</select></label>}
              <button className="button button-primary button-compact" type="button" onClick={() => void connectProvider(provider, integrationId)} disabled={Boolean(connectingProvider) || !workspaceId || !integrationId}>
                {connectingProvider === provider.provider ? "Connecting…" : providerConnections.length ? "Connect another account" : "Connect account"}
              </button>
            </div>}
          </article>;
        })}
      </section>
      {!filteredProviders.length && <p className="integration-no-results">No providers match “{search}”. Try a provider name or category.</p>}
      <section className="integration-footer-note"><strong>Operation support is explicit</strong><p>Only operations registered and tested in Sturdy will appear as workflow-ready. Other connected providers remain authorization-only until their handlers are implemented.</p></section>
    </>}
  </div>;
}