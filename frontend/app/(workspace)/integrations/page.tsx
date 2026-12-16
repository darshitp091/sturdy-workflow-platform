"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "next/navigation";
import { ConnectUI } from "@nangohq/frontend/dist/connectUI.js";

import { useAuth } from "@/components/auth-provider";
import { ProviderLogo } from "@/components/provider-logo";
import { apiRequest, type ProviderCatalogEntry, type Workspace } from "@/lib/api";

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
  if (!(error instanceof Error) || /\b(?:Nango|Supabase|Redis|API[_ -]?key|configuration|environment|egress|worker|server[- ]side)\b/i.test(error.message)) return fallback;
  return error.message;
}

function providerCapabilityCopy(provider: ProviderCatalogEntry): string {
  const operations = provider.registered_operations ?? provider.runnable_operations;
  if (!operations.length) {
    return `Connect ${provider.display_name} to preview authorization. Workflow steps for this app are not available yet.`;
  }
  const operationNames = operations.map((operation) => operation.title).join(", ");
  return provider.workflow_ready
    ? `Available workflow steps: ${operationNames}. Connect an account to add these steps.`
    : `Workflow steps are being prepared for this app. Available steps will appear here when they can run.`;
}

function providerWorkflowLabel(provider: ProviderCatalogEntry): string {
  return provider.workflow_ready ? "Live in workflows" : "Not usable in workflows yet";
}

const integrationCategories = ["All apps", "Popular", "Productivity", "CRM", "Dev Tools", "Finance", "HR", "Communication"];
const popularProviderNames = new Set(["slack", "google-mail", "gmail", "google-sheets", "notion", "airtable", "stripe", "postgres", "openai"]);

function matchesCategory(provider: ProviderCatalogEntry, selected: string): boolean {
  const identity = `${provider.provider} ${provider.display_name}`.toLowerCase().replaceAll(" ", "-");
  if (selected === "All apps") return true;
  if (selected === "Popular") return [...popularProviderNames].some((name) => identity.includes(name));
  const categories = provider.categories.map((category) => category.toLowerCase());
  if (categories.some((category) => category.includes(selected.toLowerCase()))) return true;
  const nameRules: Record<string, string[]> = {
    Productivity: ["notion", "airtable", "google-sheets", "google-mail", "gmail", "trello", "asana", "jira", "linear"],
    CRM: ["crm", "salesforce", "hubspot", "pipedrive"],
    "Dev Tools": ["developer", "dev tools", "github", "gitlab", "sentry"],
    Finance: ["finance", "accounting", "payment", "stripe", "quickbooks", "xero"],
    HR: ["human resources", "hr", "recruit", "bamboohr", "workday"],
    Communication: ["communication", "messaging", "slack", "discord", "telegram", "microsoft-teams"],
  };
  const terms = nameRules[selected] ?? [selected.toLowerCase()];
  return categories.some((category) => terms.some((term) => category.includes(term)))
    || terms.some((term) => identity.includes(term));
}

export default function IntegrationsPage() {
  const { accessToken } = useAuth();
  const searchParams = useSearchParams();
  const [searchOverride, setSearchOverride] = useState<string | null>(null);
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
  const [integrationSelection, setIntegrationSelection] = useState<Record<string, string>>({});
  const [selectedCategory, setSelectedCategory] = useState("Popular");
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
        setCatalogError("The app list isn’t available right now. Try again shortly.");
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
    const query = (searchOverride ?? searchParams.get("provider") ?? "").trim().toLowerCase();
    const configuredProviders = catalog.filter((provider) => provider.connectable && (query ? true : matchesCategory(provider, selectedCategory)));
    if (!query) return configuredProviders;
    return configuredProviders.filter((provider) => (
      `${provider.display_name} ${provider.provider} ${provider.categories.join(" ")}`.toLowerCase().includes(query)
    ));
  }, [catalog, searchOverride, searchParams, selectedCategory]);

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
      if (!session.token) throw new Error("App authorization couldn’t start. Please try again.");
      activeConnectUI = new ConnectUI({
        sessionToken: session.token,
        onEvent: async (event) => {
          if (event.type === "close") {
            connectUI.current = null;
            setConnectingProvider("");
            if (!connectionCompleted.current) setNotice("Authorization was closed. No account was connected.");
          } else if (event.type === "error") {
            setActionError("App authorization couldn’t finish. Close this window and try connecting again.");
            setConnectingProvider("");
          } else if (event.type === "connect") {
            connectionCompleted.current = true;
            if (event.payload.providerConfigKey !== integrationId) {
              setActionError("The selected app returned an unexpected response. No account was connected.");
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
              setActionError(errorMessage(requestError, "The app connection couldn’t be verified and saved."));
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
      setNotice("Connected account removed from this workspace.");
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
        <p>Apps available to connect appear here. Check whether each one can be used in a workflow before linking an account.</p>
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
      <div><strong>The app list isn’t available right now</strong><p>Try again shortly. Your existing connections haven’t been changed.</p></div>
      <button className="button button-secondary button-compact" type="button" onClick={retryCatalog}>Retry</button>
    </section>}

    {canManage === false && connections.length > 0 && <p className="integration-permission-note">Only organization owners and admins can connect or disconnect accounts.</p>}
    {selectedWorkspace && catalogError && connections.length > 0 && <section className="integration-connection-fallback" aria-label="Existing connections">
      <div className="integration-section-heading"><div><h2>Connected accounts</h2><p>Accounts already linked to {selectedWorkspace.name}’s organization.</p></div></div>
      <p className="integration-fallback-copy">Your existing connections are shown here, but can’t be managed right now. Try again shortly.</p>
      {connections.map((connection) => <div className="integration-account-row" key={connection.id}><span className="account-provider-mark">{connection.provider.slice(0, 1).toUpperCase()}</span><div><strong>{connection.provider.replaceAll("-", " ")}</strong><small>Connected {new Date(connection.created_at).toLocaleDateString()}</small></div></div>)}
    </section>}

    {catalogLoading && <div className="integration-loading" role="status">Loading apps…</div>}
    {!catalogLoading && !catalogError && workspaces.length > 0 && <>
      <section className="integration-summary-row" aria-label="App connection summary">
        <span><strong>{catalog.filter((provider) => provider.connectable).length.toLocaleString()}</strong> apps you can connect</span>
        <span><strong>{connections.length.toLocaleString()}</strong> connected {connections.length === 1 ? "account" : "accounts"}</span>
        <span><strong>{catalog.filter((provider) => provider.workflow_ready).length.toLocaleString()}</strong> usable in workflows</span>
      </section>
      <section className="integration-catalog-tools">
        <label className="integration-search"><span aria-hidden="true">⌕</span><input aria-label="Search apps" value={searchOverride ?? searchParams.get("provider") ?? ""} onChange={(event) => setSearchOverride(event.target.value)} placeholder="Search apps" /></label>
        <p>Apps that can be connected but not used in workflows are clearly marked as previews.</p>
      </section>
      <nav className="integration-category-filters" aria-label="Filter apps by category">{integrationCategories.map((category) => <button className="integration-category-filter" type="button" key={category} aria-pressed={selectedCategory === category} onClick={() => setSelectedCategory(category)}>{category}</button>)}</nav>
      {!canManage && selectedWorkspace && <p className="integration-permission-note">Only organization owners and admins can connect or disconnect accounts. You can still browse the catalog.</p>}
      <section className="integration-grid integration-provider-grid" aria-label="Apps available to connect">
        {filteredProviders.map((provider) => {
          const providerConnections = connections.filter((connection) => connection.provider === provider.provider);
          const integrationId = integrationSelection[provider.provider] || provider.integrations[0]?.id || "";
          return <article className="integration-card provider-card" key={provider.provider}>
            <header className="provider-card-heading">
              <ProviderLogo src={provider.logo_url} name={provider.display_name} className="integration-card-icon provider-brand-mark" />
              <div><strong>{provider.display_name}</strong><small>{provider.categories.slice(0, 2).join(" · ") || "Connected app"}</small></div>
            </header>
            <div className="provider-status-list">
              <span className="provider-status provider-connectable">Ready to connect</span>
              <span className={`provider-status ${provider.workflow_ready ? "provider-ready" : "provider-not-ready"}`}>{providerWorkflowLabel(provider)}</span>
            </div>
            <p className="provider-card-description">{providerCapabilityCopy(provider)}</p>
            {providerConnections.length > 0 && <div className="provider-connected-accounts">
              {providerConnections.map((connection) => <div className="integration-account-row" key={connection.id}>
                <span className="account-connected-dot" aria-hidden="true" />
                <div><strong>Connected account</strong><small>{new Date(connection.created_at).toLocaleDateString()}</small></div>
                {confirmDisconnectId === connection.id ? <span className="disconnect-confirm-actions"><button type="button" onClick={() => void disconnectProvider(connection)} disabled={disconnectingId === connection.id}>{disconnectingId === connection.id ? "Removing…" : "Confirm"}</button><button type="button" onClick={() => setConfirmDisconnectId("")}>Cancel</button></span> : <button className="disconnect-link" type="button" onClick={() => setConfirmDisconnectId(connection.id)} disabled={!canManage || Boolean(disconnectingId)}>Disconnect</button>}
              </div>)}
            </div>}
            {provider.connectable && canManage && <div className="provider-connect-actions">
              {provider.integrations.length > 1 && <label className="provider-integration-select"><span>Connection option</span><select aria-label={`Connection option for ${provider.display_name}`} value={integrationId} onChange={(event) => setIntegrationSelection((current) => ({ ...current, [provider.provider]: event.target.value }))}>{provider.integrations.map((integration) => <option value={integration.id} key={integration.id}>{integration.display_name}</option>)}</select></label>}
              {!provider.workflow_ready && <span className="provider-status-note">Not usable in workflows yet</span>}
              <button className={`button ${provider.workflow_ready ? "button-primary" : "button-secondary provider-connect-preview"} button-compact`} type="button" onClick={() => void connectProvider(provider, integrationId)} disabled={Boolean(connectingProvider) || !workspaceId || !integrationId}>
                {connectingProvider === provider.provider ? "Connecting…" : providerConnections.length ? "Connect another account" : provider.workflow_ready ? "Connect account" : "Connect (preview)"}
              </button>
            </div>}
          </article>;
        })}
      </section>
      {!filteredProviders.length && <p className="integration-no-results">No apps match this search and category. Try another filter.</p>}
      <section className="integration-footer-note"><strong>Connection and workflow support are different</strong><p>Some apps can be connected today but aren’t usable in a workflow yet.</p></section>
    </>}
  </div>;
}