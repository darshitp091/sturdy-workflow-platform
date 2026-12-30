"use client";

import Link from "next/link";
import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react";
import { initializePaddle } from "@paddle/paddle-js";
import type { Paddle } from "@paddle/paddle-js";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type Organization, type Workspace } from "@/lib/api";
import type { BillingInterval } from "@/lib/pricing";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

type BillingStatus = {
  organization_id: string;
  plan: string;
  trial_started_at: string | null;
  trial_ends_at: string | null;
  trial_used: boolean;
  annual_billing_available: boolean;
  can_manage: boolean;
  latest_refund_status: string | null;
  subscription: {
    billing_provider: string | null;
    plan: string;
    status: string;
    current_period_end: string | null;
    scheduled_cancel_at: string | null;
    execution_limit: number | null;
    billing_interval: BillingInterval | null;
  } | null;
  usage: { period_start: string; executions_started: number; execution_limit: number | null };
  usage_limit_pending: boolean;
  available_execution_limits: { standard: number | null; pro: number | null };
  checkout_environment: "sandbox" | "live";
  sandbox_checkout_available: boolean;
  live_checkout_enabled: boolean;
  checkout_available: boolean;
  checkout_disabled_reason: string | null;
};
type TeamData = {
  members: { user_id: string; email: string | null; role: string; created_at: string }[];
  invitations: { id: string; email: string; role: string; created_at: string; expires_at: string }[];
  role: string;
};
type APIKeyRecord = { id: string; name: string; key_prefix: string; key_suffix: string | null; created_at: string; last_used_at: string | null };
type CreatedAPIKey = APIKeyRecord & { key: string };
type NotificationPreferences = { workflow_failure_emails: boolean; support_update_emails: boolean; updated_at: string | null };
type AIProviderCredentialStatus = { provider: string; display_name: string; configured: boolean; created_at: string | null; updated_at: string | null };
type SettingsSection = "account" | "organization" | "team" | "billing" | "api-keys" | "ai-providers" | "notifications" | "security";
const settingsSections: SettingsSection[] = ["account", "organization", "team", "billing", "api-keys", "ai-providers", "notifications", "security"];

const paddleClientToken = process.env.NEXT_PUBLIC_PADDLE_CLIENT_TOKEN ?? "";
const paddleEnvironment = process.env.NEXT_PUBLIC_PADDLE_ENVIRONMENT === "live" ? "live" : "sandbox";

function formatBillingAmount(amount: string, currency: string) {
  const fractionDigits = new Intl.NumberFormat(undefined, { style: "currency", currency }).resolvedOptions().maximumFractionDigits ?? 2;
  const number = Number(amount) / (10 ** fractionDigits);
  return new Intl.NumberFormat(undefined, { style: "currency", currency }).format(number);
}

export default function SettingsPage() {
  const { accessToken, user } = useAuth();
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [error, setError] = useState("");
  const [billingStatus, setBillingStatus] = useState<BillingStatus | null>(null);
  const [billingError, setBillingError] = useState("");
  const [billingLoading, setBillingLoading] = useState(true);
  const [checkoutError, setCheckoutError] = useState("");
  const [checkoutNotice, setCheckoutNotice] = useState("");
  const [checkoutPlan, setCheckoutPlan] = useState("");
  const [trialPlanPreview, setTrialPlanPreview] = useState<{ plan: "standard" | "pro"; billing_interval: BillingInterval; amount: string; currency_code: string } | null>(null);
  const [trialPlanLoading, setTrialPlanLoading] = useState(false);
  const [cancellationConfirmation, setCancellationConfirmation] = useState(false);
  const [cancellingSubscription, setCancellingSubscription] = useState(false);
  const [paddle, setPaddle] = useState<Paddle | null>(null);
  const [organizationName, setOrganizationName] = useState("");
  const [team, setTeam] = useState<TeamData | null>(null);
  const [teamUnavailable, setTeamUnavailable] = useState(false);
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<"member" | "viewer">("member");
  const [inviting, setInviting] = useState(false);
  const [savingOrganization, setSavingOrganization] = useState(false);
  const [accountEmail, setAccountEmail] = useState(user?.email ?? "");
  const [newPassword, setNewPassword] = useState("");
  const [savingProfile, setSavingProfile] = useState(false);
  const [preferences, setPreferences] = useState<NotificationPreferences>({ workflow_failure_emails: true, support_update_emails: true, updated_at: null });
  const [savingPreferences, setSavingPreferences] = useState(false);
  const [apiKeys, setApiKeys] = useState<APIKeyRecord[]>([]);
  const [apiKeysUnavailable, setApiKeysUnavailable] = useState(false);
  const [apiKeyName, setApiKeyName] = useState("");
  const [creatingApiKey, setCreatingApiKey] = useState(false);
  const [createdApiKey, setCreatedApiKey] = useState<CreatedAPIKey | null>(null);
  const [aiProviderCredentials, setAIProviderCredentials] = useState<AIProviderCredentialStatus[]>([]);
  const [aiProviderCredentialsUnavailable, setAIProviderCredentialsUnavailable] = useState(false);
  const [aiProviderCredentialsLoading, setAIProviderCredentialsLoading] = useState(false);
  const [aiProviderKeyDrafts, setAIProviderKeyDrafts] = useState<Record<string, string>>({});
  const [savingAIProvider, setSavingAIProvider] = useState("");
  const [settingsNotice, setSettingsNotice] = useState("");
  const [settingsActionError, setSettingsActionError] = useState("");
  const [activeSection, setActiveSection] = useState<SettingsSection>("account");

  useEffect(() => {
    function activateHashSection() {
      const section = window.location.hash.slice(1);
      if (settingsSections.includes(section as SettingsSection)) setActiveSection(section as SettingsSection);
    }
    activateHashSection();
    window.addEventListener("hashchange", activateHashSection);
    return () => window.removeEventListener("hashchange", activateHashSection);
  }, []);

  useEffect(() => {
    const tokenPrefix = paddleEnvironment === "live" ? "live_" : "test_";
    if (!paddleClientToken.startsWith(tokenPrefix)) return;
    let active = true;
    const paddleJsEnvironment = paddleEnvironment === "live" ? "production" : "sandbox";
    void initializePaddle({ token: paddleClientToken, environment: paddleJsEnvironment }).then((instance) => {
      if (active && instance) setPaddle(instance);
    }).catch(() => {
      if (active) setCheckoutError(`${paddleEnvironment === "live" ? "Live" : "Preview"} checkout could not be initialized.`);
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    Promise.all([apiRequest<Organization[]>("/organizations", accessToken), apiRequest<Workspace[]>("/workspaces", accessToken)])
      .then(async ([organizations, workspaces]) => {
        if (!active) return;
        setOrganization(organizations[0] ?? null);
        setOrganizationName(organizations[0]?.name ?? "");
        setWorkspace(workspaces[0] ?? null);
        setAccountEmail(user?.email ?? "");
        const selectedWorkspace = workspaces[0];
        if (!selectedWorkspace) {
          setBillingLoading(false);
          return;
        }
        const selectedOrganization = organizations[0];
        if (selectedOrganization) {
          const [teamResult, preferenceResult, apiKeyResult, aiProviderResult] = await Promise.allSettled([
            apiRequest<TeamData>(`/organizations/${encodeURIComponent(selectedOrganization.id)}/members`, accessToken),
            apiRequest<NotificationPreferences>(`/organizations/${encodeURIComponent(selectedOrganization.id)}/notification-preferences`, accessToken),
            apiRequest<APIKeyRecord[]>(`/organizations/${encodeURIComponent(selectedOrganization.id)}/api-keys`, accessToken),
            apiRequest<{ providers: AIProviderCredentialStatus[] }>(`/organizations/${encodeURIComponent(selectedOrganization.id)}/ai-provider-credentials`, accessToken),
          ]);
          if (!active) return;
          if (teamResult.status === "fulfilled") {
            setTeam(teamResult.value);
            setTeamUnavailable(false);
          } else {
            setTeamUnavailable(true);
          }
          if (preferenceResult.status === "fulfilled") setPreferences(preferenceResult.value);
          if (apiKeyResult.status === "fulfilled") {
            setApiKeys(apiKeyResult.value);
            setApiKeysUnavailable(false);
          } else {
            setApiKeysUnavailable(true);
          }
          if (aiProviderResult.status === "fulfilled") {
            setAIProviderCredentials(aiProviderResult.value.providers);
            setAIProviderCredentialsUnavailable(false);
          } else {
            setAIProviderCredentialsUnavailable(true);
          }
        }
        return apiRequest<BillingStatus>(`/billing/status?workspace_id=${encodeURIComponent(selectedWorkspace.id)}`, accessToken)
          .then((status) => { if (active) setBillingStatus(status); })
          .catch((requestError: unknown) => { if (active) setBillingError(requestError instanceof Error ? requestError.message : "Could not load billing status."); })
          .finally(() => { if (active) setBillingLoading(false); });
      })
      .catch((requestError: unknown) => {
        if (active) {
          setError(requestError instanceof Error ? requestError.message : "Could not load settings.");
          setBillingLoading(false);
        }
      });
    return () => { active = false; };
  }, [accessToken, user?.email]);

  async function saveOrganization(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !organization || savingOrganization || !organizationName.trim()) return;
    setSavingOrganization(true);
    setSettingsActionError("");
    setSettingsNotice("");
    try {
      const updated = await apiRequest<Organization>(`/organizations/${encodeURIComponent(organization.id)}`, accessToken, {
        method: "PATCH",
        body: JSON.stringify({ name: organizationName.trim() }),
      });
      setOrganization(updated);
      setOrganizationName(updated.name);
      setSettingsNotice("Organization name saved.");
    } catch (requestError) {
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not save the organization name.");
    } finally {
      setSavingOrganization(false);
    }
  }

  async function inviteMember(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !organization || inviting || !inviteEmail.trim()) return;
    setInviting(true);
    setSettingsActionError("");
    setSettingsNotice("");
    try {
      await apiRequest(`/organizations/${encodeURIComponent(organization.id)}/invitations`, accessToken, {
        method: "POST",
        body: JSON.stringify({ email: inviteEmail.trim(), role: inviteRole }),
      });
      setInviteEmail("");
      setSettingsNotice("Invitation sent. The new member will appear after accepting it.");
      setTeam(await apiRequest<TeamData>(`/organizations/${encodeURIComponent(organization.id)}/members`, accessToken));
    } catch (requestError) {
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not send this invitation.");
    } finally {
      setInviting(false);
    }
  }

  async function revokeInvitation(invitationId: string) {
    if (!accessToken || !organization) return;
    setSettingsActionError("");
    try {
      await apiRequest(`/organizations/${encodeURIComponent(organization.id)}/invitations/${encodeURIComponent(invitationId)}`, accessToken, { method: "DELETE" });
      setTeam(await apiRequest<TeamData>(`/organizations/${encodeURIComponent(organization.id)}/members`, accessToken));
      setSettingsNotice("Invitation revoked.");
    } catch (requestError) {
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not revoke this invitation.");
    }
  }

  async function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const supabase = getSupabaseBrowserClient();
    if (!supabase || savingProfile || (!accountEmail.trim() && !newPassword)) return;
    setSavingProfile(true);
    setSettingsActionError("");
    setSettingsNotice("");
    try {
      if (accountEmail.trim() && accountEmail.trim() !== user?.email) {
        const { error: emailError } = await supabase.auth.updateUser({ email: accountEmail.trim() });
        if (emailError) throw emailError;
        setSettingsNotice("Check your new email address to confirm the change.");
      }
      if (newPassword) {
        const { error: passwordError } = await supabase.auth.updateUser({ password: newPassword });
        if (passwordError) throw passwordError;
        setNewPassword("");
        setSettingsNotice((current) => current ? `${current} Password updated.` : "Password updated.");
      }
    } catch {
      setSettingsActionError("We couldn’t update your account. Check the information and try again.");
    } finally {
      setSavingProfile(false);
    }
  }

  async function savePreferences(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !organization || savingPreferences) return;
    setSavingPreferences(true);
    setSettingsActionError("");
    setSettingsNotice("");
    try {
      const updated = await apiRequest<NotificationPreferences>(`/organizations/${encodeURIComponent(organization.id)}/notification-preferences`, accessToken, {
        method: "PUT",
        body: JSON.stringify({ workflow_failure_emails: preferences.workflow_failure_emails, support_update_emails: preferences.support_update_emails }),
      });
      setPreferences(updated);
      setSettingsNotice("Notification preferences saved. Workflow-failure email alerts aren’t available yet.");
    } catch (requestError) {
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not save notification preferences.");
    } finally {
      setSavingPreferences(false);
    }
  }

  async function createApiKey(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!accessToken || !organization || creatingApiKey || !apiKeyName.trim()) return;
    setCreatingApiKey(true);
    setCreatedApiKey(null);
    setSettingsActionError("");
    setSettingsNotice("");
    try {
      const created = await apiRequest<CreatedAPIKey>(`/organizations/${encodeURIComponent(organization.id)}/api-keys`, accessToken, {
        method: "POST",
        body: JSON.stringify({ name: apiKeyName.trim() }),
      });
      const { key: secret, ...record } = created;
      setCreatedApiKey({ ...record, key: secret });
      setApiKeys((current) => [record, ...current]);
      setApiKeyName("");
      setSettingsNotice("API key created. Copy it now; you won’t be able to view it again.");
    } catch (requestError) {
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not create an API key.");
    } finally {
      setCreatingApiKey(false);
    }
  }

  async function revokeApiKey(apiKeyId: string) {
    if (!accessToken || !organization) return;
    setSettingsActionError("");
    setSettingsNotice("");
    try {
      await apiRequest(`/organizations/${encodeURIComponent(organization.id)}/api-keys/${encodeURIComponent(apiKeyId)}`, accessToken, { method: "DELETE" });
      setApiKeys((current) => current.filter((key) => key.id !== apiKeyId));
      if (createdApiKey?.id === apiKeyId) setCreatedApiKey(null);
      setSettingsNotice("API key revoked.");
    } catch (requestError) {
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not revoke this API key.");
    }
  }

  async function refreshAIProviderCredentials() {
    if (!accessToken || !organization) return;
    setAIProviderCredentialsLoading(true);
    setSettingsActionError("");
    try {
      const result = await apiRequest<{ providers: AIProviderCredentialStatus[] }>(
        `/organizations/${encodeURIComponent(organization.id)}/ai-provider-credentials`,
        accessToken,
      );
      setAIProviderCredentials(result.providers);
      setAIProviderCredentialsUnavailable(false);
    } catch (requestError) {
      setAIProviderCredentialsUnavailable(true);
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not load AI provider settings.");
    } finally {
      setAIProviderCredentialsLoading(false);
    }
  }

  async function saveAIProviderKey(provider: string) {
    const apiKey = aiProviderKeyDrafts[provider]?.trim();
    if (!accessToken || !organization || !apiKey || savingAIProvider) return;
    setSavingAIProvider(provider);
    setSettingsActionError("");
    setSettingsNotice("");
    try {
      await apiRequest(`/organizations/${encodeURIComponent(organization.id)}/ai-provider-credentials/${encodeURIComponent(provider)}`, accessToken, {
        method: "PUT",
        body: JSON.stringify({ api_key: apiKey }),
      });
      setAIProviderKeyDrafts((current) => ({ ...current, [provider]: "" }));
      setSettingsNotice("Provider key saved securely. The key value is not displayed again.");
      await refreshAIProviderCredentials();
    } catch (requestError) {
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not save this provider key.");
    } finally {
      setSavingAIProvider("");
    }
  }

  async function removeAIProviderKey(provider: string) {
    if (!accessToken || !organization || savingAIProvider) return;
    setSavingAIProvider(provider);
    setSettingsActionError("");
    setSettingsNotice("");
    try {
      await apiRequest(`/organizations/${encodeURIComponent(organization.id)}/ai-provider-credentials/${encodeURIComponent(provider)}`, accessToken, { method: "DELETE" });
      setSettingsNotice("Provider key removed.");
      await refreshAIProviderCredentials();
    } catch (requestError) {
      setSettingsActionError(requestError instanceof Error ? requestError.message : "Could not remove this provider key.");
    } finally {
      setSavingAIProvider("");
    }
  }

  async function refreshBillingStatus() {
    if (!accessToken || !workspace) return;
    setBillingLoading(true);
    setBillingError("");
    try {
      setBillingStatus(await apiRequest<BillingStatus>(`/billing/status?workspace_id=${encodeURIComponent(workspace.id)}`, accessToken));
    } catch (requestError) {
      setBillingError(requestError instanceof Error ? requestError.message : "Could not load billing status.");
    } finally {
      setBillingLoading(false);
    }
  }

  async function previewTrialPlanChange(plan: "standard" | "pro", billingInterval: BillingInterval) {
    if (!accessToken || !workspace) return;
    setTrialPlanLoading(true);
    setCheckoutError("");
    setCheckoutNotice("");
    setTrialPlanPreview(null);
    try {
      setTrialPlanPreview(await apiRequest<{ plan: "standard" | "pro"; billing_interval: BillingInterval; amount: string; currency_code: string }>("/billing/trial-plan-preview", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, plan, billing_interval: billingInterval }),
      }));
    } catch (requestError) {
      setCheckoutError(requestError instanceof Error ? requestError.message : "Could not preview the trial plan change.");
    } finally {
      setTrialPlanLoading(false);
    }
  }

  async function confirmTrialPlanChange() {
    if (!accessToken || !workspace || !trialPlanPreview) return;
    setTrialPlanLoading(true);
    setCheckoutError("");
    setCheckoutNotice("");
    try {
      const result = await apiRequest<{ plan: "standard" | "pro"; billing_interval: BillingInterval; status: string }>("/billing/trial-plan", accessToken, {
        method: "POST",
        body: JSON.stringify({
          workspace_id: workspace.id,
          plan: trialPlanPreview.plan,
          billing_interval: trialPlanPreview.billing_interval,
          expected_amount: trialPlanPreview.amount,
          expected_currency_code: trialPlanPreview.currency_code,
        }),
      });
      setBillingStatus((current) => current ? {
        ...current,
        plan: result.plan,
        subscription: current.subscription ? { ...current.subscription, plan: result.plan, billing_interval: result.billing_interval } : null,
      } : current);
      setTrialPlanPreview(null);
      setCheckoutNotice(`Your trial plan is now ${result.plan} with ${result.billing_interval} billing. The displayed recurring price will apply when the trial ends; no charge was made for this change.`);
      await refreshBillingStatus();
    } catch (requestError) {
      setCheckoutError(requestError instanceof Error ? requestError.message : "Could not update the trial plan.");
    } finally {
      setTrialPlanLoading(false);
    }
  }

  async function cancelSubscription() {
    if (!accessToken || !workspace) return;
    setCancellingSubscription(true);
    setCheckoutError("");
    setCheckoutNotice("");
    try {
      const result = await apiRequest<{ status: string; effective_at?: string | null; refund_status?: string | null; already_canceled?: boolean }>("/billing/cancel", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id }),
      });
      setCancellationConfirmation(false);
      if (result.already_canceled) {
        setCheckoutNotice("This subscription is already canceled and will not renew.");
      } else if (result.status === "canceled" && billingStatus?.subscription?.status === "trialing") {
        setCheckoutNotice("Your trial was canceled. It will not convert to a paid subscription.");
      } else if (result.status === "canceled") {
        setCheckoutNotice("The subscription was canceled immediately and will not renew.");
      } else {
        const effectiveDate = result.effective_at ? new Date(result.effective_at).toLocaleDateString() : "the end of the current billing period";
        const refundNotice = result.refund_status === "pending_approval" || result.refund_status === "requested"
          ? " A full refund request was submitted to the payment provider and is pending review."
          : result.refund_status === "approved"
            ? " The payment provider approved a refund; paid access is paused."
            : result.refund_status === "rejected"
              ? " The payment provider rejected the refund request; access continues through the paid period."
              : result.refund_status === "submission_unknown"
                ? " The refund request status is being checked with the payment provider; contact support if it does not update."
                : "";
        setCheckoutNotice(`Cancellation is scheduled for ${effectiveDate}.${refundNotice}`);
      }
      await refreshBillingStatus();
    } catch (requestError) {
      setCheckoutError(requestError instanceof Error ? requestError.message : "Could not cancel the subscription.");
    } finally {
      setCancellingSubscription(false);
    }
  }

  async function startPaddleCheckout(plan: "standard" | "pro", billingInterval: BillingInterval) {
    if (!accessToken || !workspace || !paddle || !billingStatus?.checkout_available) return;
    if (billingStatus.checkout_environment !== paddleEnvironment) {
      setCheckoutError("The frontend and backend checkout modes do not match.");
      return;
    }
    const isLiveCheckout = billingStatus.checkout_environment === "live";
    if (isLiveCheckout && !window.confirm("This opens live checkout. If you complete payment, your real payment method may be charged. Continue?")) return;
    if (billingInterval === "yearly" && !billingStatus.annual_billing_available) {
      setCheckoutError("Yearly billing is not configured yet. Choose monthly billing or try again later.");
      return;
    }
    const checkoutKey = `${plan}-${billingInterval}`;
    setCheckoutPlan(checkoutKey);
    setCheckoutError("");
    setCheckoutNotice("");
    try {
      const transaction = await apiRequest<{ transaction_id: string }>("/billing/checkout", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, plan, billing_interval: billingInterval }),
      });
      paddle.Checkout.open({ transactionId: transaction.transaction_id });
      setCheckoutNotice(isLiveCheckout
        ? "Live checkout opened. Review the price, currency, and renewal terms before confirming payment."
        : "Preview checkout opened. No live payment will be collected.");
    } catch (requestError) {
      setCheckoutError(requestError instanceof Error ? requestError.message : `Could not open ${billingStatus.checkout_environment} checkout.`);
    } finally {
      setCheckoutPlan("");
    }
  }

  const checkoutModeEnabled = billingStatus?.checkout_environment === "live"
    ? billingStatus.live_checkout_enabled
    : billingStatus?.sandbox_checkout_available;
  const checkoutReady = Boolean(
    paddle
    && billingStatus?.can_manage
    && billingStatus?.checkout_available
    && billingStatus.checkout_environment === paddleEnvironment
    && checkoutModeEnabled,
  );
  const trialEnd = billingStatus?.trial_ends_at ? new Date(billingStatus.trial_ends_at).toLocaleDateString() : "—";
  const scheduledCancelDate = billingStatus?.subscription?.scheduled_cancel_at
    ? new Date(billingStatus.subscription.scheduled_cancel_at).toLocaleDateString()
    : null;
  const currentSubscription = billingStatus?.subscription ?? null;

  function openSettingsSection(section: SettingsSection) {
    setActiveSection(section);
    window.history.replaceState(null, "", `#${section}`);
  }

  function moveSettingsTab(event: KeyboardEvent<HTMLButtonElement>, section: SettingsSection) {
    const currentIndex = settingsSections.indexOf(section);
    const nextIndex = event.key === "ArrowDown" || event.key === "ArrowRight"
      ? (currentIndex + 1) % settingsSections.length
      : event.key === "ArrowUp" || event.key === "ArrowLeft"
        ? (currentIndex - 1 + settingsSections.length) % settingsSections.length
        : event.key === "Home" ? 0 : event.key === "End" ? settingsSections.length - 1 : -1;
    if (nextIndex < 0) return;
    event.preventDefault();
    const nextSection = settingsSections[nextIndex];
    openSettingsSection(nextSection);
    window.requestAnimationFrame(() => document.getElementById(`settings-tab-${nextSection}`)?.focus());
  }

  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Account and access</p><h1>Settings</h1><p>Organization details and account access.</p></div></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    {settingsNotice && <div className="inline-success" role="status">{settingsNotice}</div>}
    {settingsActionError && <div className="inline-alert" role="alert">{settingsActionError}</div>}
    <div className="settings-experience">
      <nav className="settings-subnav" role="tablist" aria-label="Settings sections" aria-orientation="vertical">
        {([ ["account", "Account", "◉"], ["organization", "Organization", "◇"], ["team", "Team", "♧"], ["billing", "Billing", "$"], ["api-keys", "API Keys", "⌘"], ["ai-providers", "AI providers", "✳"], ["notifications", "Notifications", "♧"], ["security", "Security", "◆"] ] as const).map(([section, label, icon]) => <button key={section} id={`settings-tab-${section}`} type="button" role="tab" aria-controls={`settings-panel-${section}`} aria-selected={activeSection === section} tabIndex={activeSection === section ? 0 : -1} className={activeSection === section ? "is-active" : ""} onKeyDown={(event) => moveSettingsTab(event, section)} onClick={() => openSettingsSection(section)}><span aria-hidden="true">{icon}</span>{label}</button>)}
      </nav>
      <section className="settings-grid settings-grid-expanded settings-content">
      <article id="settings-panel-account" role="tabpanel" aria-labelledby="settings-tab-account" tabIndex={0} className="settings-panel" hidden={activeSection !== "account"}>
        <div className="settings-panel-header"><div><h2>Your account</h2><p>Update your email address or password.</p></div></div>
        <form className="settings-inline-form" onSubmit={saveProfile}>
          <label>Email address<input type="email" autoComplete="email" value={accountEmail} onChange={(event) => setAccountEmail(event.target.value)} required /></label>
          <label>New password <span>(leave blank to keep your current password)</span><input type="password" autoComplete="new-password" minLength={12} value={newPassword} onChange={(event) => setNewPassword(event.target.value)} placeholder="At least 12 characters" /></label>
          <div className="settings-inline-actions"><button className="button button-secondary button-compact" type="submit" disabled={savingProfile || (accountEmail.trim() === user?.email && !newPassword)}>{savingProfile ? "Saving…" : "Save account changes"}</button></div>
        </form>
      </article>
      <article id="settings-panel-organization" role="tabpanel" aria-labelledby="settings-tab-organization" tabIndex={0} className="settings-panel" hidden={activeSection !== "organization"}>
        <div className="settings-panel-header"><div><h2>Organization</h2><p>Organization details are shared with your team.</p></div></div>
        <form className="settings-inline-form" onSubmit={saveOrganization}>
          <label>Organization name<input value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} maxLength={120} required disabled={!team || !["owner", "admin"].includes(team.role)} /></label>
          <div className="settings-value"><span>Current plan</span><strong>{organization?.plan ?? "Loading…"}</strong></div>
          <div className="settings-value"><span>Workspace</span><strong>{workspace?.name ?? "Loading…"}</strong></div>
          <div className="settings-inline-actions"><button className="button button-secondary button-compact" type="submit" disabled={savingOrganization || !organization || !team || !["owner", "admin"].includes(team.role) || !organizationName.trim()}>{savingOrganization ? "Saving…" : "Save organization"}</button></div>
        </form>
      </article>
      <article id="settings-panel-team" role="tabpanel" aria-labelledby="settings-tab-team" tabIndex={0} className="settings-panel settings-panel-full" hidden={activeSection !== "team"}>
        <div className="settings-panel-header"><div><h2>Team members</h2><p>Review access by role and invite teammates to this organization.</p></div></div>
        {teamUnavailable && <p className="settings-inline-message">Team details aren’t available right now. Only organization owners and admins can manage members.</p>}
        {team && <>
          <div className="settings-member-list" aria-label="Organization members">{team.members.map((member) => <div className="settings-member-row" key={member.user_id}><span><strong>{member.email ?? "Team member"}</strong><small>Joined {new Date(member.created_at).toLocaleDateString()}</small></span><span className={`settings-role-badge role-${member.role}`}>{member.role}</span></div>)}</div>
          {team.invitations.length > 0 && <div className="settings-member-list" aria-label="Pending invitations">{team.invitations.map((invitation) => <div className="settings-member-row" key={invitation.id}><span><strong>{invitation.email}</strong><small>Invitation pending · expires {new Date(invitation.expires_at).toLocaleDateString()}</small></span><span className="settings-inline-actions"><span className={`settings-role-badge role-${invitation.role}`}>{invitation.role}</span><button className="settings-text-button" type="button" onClick={() => void revokeInvitation(invitation.id)}>Revoke</button></span></div>)}</div>}
          {team.role === "owner" || team.role === "admin" ? <form className="settings-inline-form settings-invite-form" onSubmit={inviteMember}><label>Invite by email<input type="email" autoComplete="off" value={inviteEmail} onChange={(event) => setInviteEmail(event.target.value)} placeholder="teammate@example.com" required /></label><label>Role<select value={inviteRole} onChange={(event) => setInviteRole(event.target.value as "member" | "viewer")}><option value="member">Member — can build workflows</option><option value="viewer">Viewer — can view workspace</option></select></label><div className="settings-inline-actions"><button className="button button-primary button-compact" type="submit" disabled={inviting || !inviteEmail.trim()}>{inviting ? "Sending invite…" : "Invite member"}</button></div></form> : <p className="settings-inline-message">Only an owner or admin can invite members.</p>}
        </>}
      </article>
      <article id="settings-panel-notifications" role="tabpanel" aria-labelledby="settings-tab-notifications" tabIndex={0} className="settings-panel" hidden={activeSection !== "notifications"}>
        <div className="settings-panel-header"><div><h2>Notifications</h2><p>Choose the updates you’d like to receive.</p></div></div>
        <form onSubmit={savePreferences}>
          <label className="settings-preference-row"><input type="checkbox" checked={preferences.workflow_failure_emails} onChange={(event) => setPreferences((current) => ({ ...current, workflow_failure_emails: event.target.checked }))} /><span><strong>Workflow failures</strong><small>Email alerts for failed workflow runs are not available yet.</small></span></label>
          <label className="settings-preference-row"><input type="checkbox" checked={preferences.support_update_emails} onChange={(event) => setPreferences((current) => ({ ...current, support_update_emails: event.target.checked }))} /><span><strong>Support request updates</strong><small>Receive email when staff replies to your request.</small></span></label>
          <div className="settings-inline-actions"><button className="button button-secondary button-compact" type="submit" disabled={savingPreferences || !organization}>{savingPreferences ? "Saving…" : "Save preferences"}</button></div>
        </form>
      </article>
      <article id="settings-panel-api-keys" role="tabpanel" aria-labelledby="settings-tab-api-keys" tabIndex={0} className="settings-panel" hidden={activeSection !== "api-keys"}>
        <div className="settings-panel-header"><div><h2>API keys</h2><p>Read workflow and run details from your own tools.</p></div></div>
        {apiKeysUnavailable && <p className="settings-inline-message">API keys aren’t available for this account right now.</p>}
        {apiKeys.length > 0 && <div className="settings-member-list" aria-label="API keys">{apiKeys.map((key) => <div className="settings-member-row" key={key.id}><span><strong>{key.name}</strong><small><code>{key.key_prefix}••••{key.key_suffix ?? "••••"}</code> · Created {new Date(key.created_at).toLocaleDateString()}{key.last_used_at ? ` · Last used ${new Date(key.last_used_at).toLocaleDateString()}` : " · Not used yet"}</small></span>{team?.role === "owner" && <button className="settings-text-button" type="button" onClick={() => void revokeApiKey(key.id)}>Revoke</button>}</div>)}</div>}
        {!apiKeysUnavailable && !apiKeys.length && <p className="settings-inline-message">No API keys yet.</p>}
        {team?.role === "owner" ? <form className="settings-inline-form" onSubmit={createApiKey}><label>Key name<input value={apiKeyName} onChange={(event) => setApiKeyName(event.target.value)} maxLength={120} placeholder="For example, reporting tool" required /></label><div className="settings-inline-actions"><button className="button button-secondary button-compact" type="submit" disabled={creatingApiKey || !apiKeyName.trim() || apiKeys.length >= 10}>{creatingApiKey ? "Creating…" : "Generate new key"}</button><small>Up to 10 keys. Keys can only read workflow and execution metadata.</small></div></form> : <p className="settings-inline-message">Only the organization owner can create or revoke API keys.</p>}
        {createdApiKey && <div className="settings-secret-output"><strong>Copy this key now</strong><code>{createdApiKey.key}</code><div className="settings-inline-actions"><button className="button button-secondary button-compact" type="button" onClick={() => void navigator.clipboard.writeText(createdApiKey.key).then(() => setSettingsNotice("API key copied."), () => setSettingsActionError("Clipboard access was blocked. Select and copy the key above."))}>Copy key</button><button className="settings-text-button" type="button" onClick={() => setCreatedApiKey(null)}>Hide key</button></div></div>}
      </article>
      <article id="settings-panel-ai-providers" role="tabpanel" aria-labelledby="settings-tab-ai-providers" tabIndex={0} className="settings-panel settings-panel-full" hidden={activeSection !== "ai-providers"}>
        <div className="settings-panel-header"><div><h2>AI provider keys</h2><p>Connect your own provider account for AI nodes. Keys are encrypted by Sturdy and never stored in workflow definitions or shown again.</p></div><button className="button button-secondary button-compact" type="button" onClick={() => void refreshAIProviderCredentials()} disabled={aiProviderCredentialsLoading}>{aiProviderCredentialsLoading ? "Refreshing…" : "Refresh"}</button></div>
        {team && !["owner", "admin"].includes(team.role) ? <p className="settings-inline-message">Only an organization owner or admin can add or remove provider keys.</p> : null}
        {aiProviderCredentialsUnavailable && <p className="settings-inline-message">AI provider key management isn’t available for this account right now.</p>}
        {!aiProviderCredentialsUnavailable && aiProviderCredentials.map((provider) => <form className="settings-inline-form" key={provider.provider} onSubmit={(event) => { event.preventDefault(); void saveAIProviderKey(provider.provider); }}>
          <label>{provider.display_name} API key<input type="password" autoComplete="new-password" value={aiProviderKeyDrafts[provider.provider] ?? ""} onChange={(event) => setAIProviderKeyDrafts((current) => ({ ...current, [provider.provider]: event.target.value }))} placeholder={provider.configured ? "Enter a replacement key" : "Paste your provider key"} maxLength={4096} disabled={!team || !["owner", "admin"].includes(team.role)} /></label>
          <div className="settings-inline-actions"><button className="button button-secondary button-compact" type="submit" disabled={!team || !["owner", "admin"].includes(team.role) || savingAIProvider === provider.provider || !aiProviderKeyDrafts[provider.provider]?.trim()}>{savingAIProvider === provider.provider ? "Saving…" : provider.configured ? "Replace key" : "Save key"}</button>{provider.configured && <button className="settings-text-button" type="button" onClick={() => void removeAIProviderKey(provider.provider)} disabled={!team || !["owner", "admin"].includes(team.role) || savingAIProvider === provider.provider}>Remove key</button>}<small>{provider.configured ? "Key configured; value hidden" : "No key configured"}</small></div>
        </form>)}
      </article>
      <article id="settings-panel-security" role="tabpanel" aria-labelledby="settings-tab-security" tabIndex={0} className="settings-panel settings-panel-full" hidden={activeSection !== "security"}><h2>Security and compliance</h2><p>Your organization’s workspace data is separated from other organizations. Sturdy has not completed SOC 2 or GDPR certification.</p></article>
      <article id="settings-panel-billing" role="tabpanel" aria-labelledby="settings-tab-billing" tabIndex={0} className="settings-panel billing-settings-panel" hidden={activeSection !== "billing"}>
        <div className="billing-panel-heading"><div><h2>Billing</h2><p>{billingStatus?.checkout_environment === "live" ? "Live checkout is configured. Completing payment can charge a real payment method." : "Preview checkout. No live payment will be collected."}</p></div><button className="button button-secondary button-compact" type="button" onClick={() => void refreshBillingStatus()} disabled={billingLoading || !workspace}>{billingLoading ? "Refreshing…" : "Refresh"}</button></div>
        {billingError && <p className="billing-inline-error" role="alert">{billingError}</p>}
        {billingLoading && <p className="billing-muted">Loading plan and usage…</p>}
        {!billingLoading && billingStatus && <>
          <div className="billing-status-grid">
            <div className="settings-value workspace-stat-card"><span>Current plan</span><strong>{billingStatus.plan}</strong></div>
            <div className="settings-value workspace-stat-card"><span>Trial ends</span><strong>{trialEnd}</strong></div>
            <div className="settings-value workspace-stat-card"><span>Executions this month</span><strong>{billingStatus.usage.executions_started.toLocaleString()}</strong></div>
            <div className="settings-value workspace-stat-card"><span>Monthly execution cap</span><strong>{billingStatus.usage_limit_pending ? "Pending approval" : billingStatus.usage.execution_limit?.toLocaleString()}</strong></div>
          </div>
          {billingStatus.subscription && <p className="billing-muted">Subscription status: <strong>{billingStatus.subscription.status}</strong>{billingStatus.subscription.billing_interval ? ` · Billed ${billingStatus.subscription.billing_interval}` : ""}{billingStatus.subscription.current_period_end ? ` · Renews or ends ${new Date(billingStatus.subscription.current_period_end).toLocaleDateString()}` : ""}{scheduledCancelDate ? ` · Cancellation scheduled ${scheduledCancelDate}` : ""}</p>}
          {billingStatus.latest_refund_status === "pending_approval" || billingStatus.latest_refund_status === "requested" ? <p className="billing-pending-note">Your payment provider is reviewing the refund request. Access is paused only if approved; if rejected, cancellation still stops the next renewal.</p> : null}
          {billingStatus.latest_refund_status === "approved" && <p className="billing-inline-error">The payment provider approved a refund for this subscription. Workspace execution access is paused.</p>}
          {billingStatus.latest_refund_status === "rejected" && <p className="billing-pending-note">The payment provider rejected the refund request. Your cancellation still stops the next renewal; access remains through the paid period.</p>}
          {billingStatus.latest_refund_status === "submission_unknown" && <p className="billing-inline-error">The refund request status could not be confirmed yet. Contact support if it does not update.</p>}
          {billingStatus.usage_limit_pending && !billingStatus.live_checkout_enabled && <p className="billing-pending-note">Usage limits will be approved before live subscriptions open.</p>}
          {billingStatus.live_checkout_enabled && <p className="billing-muted">Monthly execution caps: Standard {billingStatus.available_execution_limits.standard?.toLocaleString()} · Pro {billingStatus.available_execution_limits.pro?.toLocaleString()}</p>}
          {!billingStatus.checkout_available && <p className="billing-muted">{billingStatus.checkout_environment === "live" ? "Live" : "Preview"} checkout isn’t available yet. You can still review the plan details.</p>}
          {billingStatus.checkout_available && billingStatus.checkout_environment !== paddleEnvironment && <p className="billing-inline-error">The frontend and backend checkout modes do not match; checkout is blocked.</p>}
          {billingStatus.checkout_available && billingStatus.checkout_environment === paddleEnvironment && !paddle && <p className="billing-muted">Checkout client configuration for this mode isn’t available.</p>}
        </>}
        {checkoutError && <p className="billing-inline-error" role="alert">{checkoutError}</p>}
        {checkoutNotice && <p className="billing-inline-success" role="status">{checkoutNotice}</p>}
        {billingStatus?.can_manage && currentSubscription?.status === "trialing" && <div className="billing-action-card">
          <strong>Change your trial plan</strong>
          <p>Preview the recurring price and billing interval first. A confirmed change updates this trial and does not charge now or ask you to enter payment details again.</p>
          <div className="billing-checkout-actions">
          {(["standard", "pro"] as const).flatMap((plan) => (["monthly", "yearly"] as const)
            .filter((interval) => plan !== currentSubscription.plan || interval !== currentSubscription.billing_interval)
            .map((interval) => <button key={`${plan}-${interval}`} className="button button-secondary button-compact" type="button" onClick={() => void previewTrialPlanChange(plan, interval)} disabled={trialPlanLoading || (interval === "yearly" && !billingStatus.annual_billing_available)}>{trialPlanLoading ? "Loading price…" : `Preview ${plan === "standard" ? "Standard" : "Pro"} ${interval}`}</button>))}
          </div>
          {!billingStatus.annual_billing_available && <p className="billing-muted">Yearly billing will be available after the annual prices are configured.</p>}
          {trialPlanPreview && <div className="billing-plan-confirmation" role="status">
          <p>After the trial, your payment method will be charged <strong>{formatBillingAmount(trialPlanPreview.amount, trialPlanPreview.currency_code)}</strong> per {trialPlanPreview.billing_interval === "yearly" ? "year" : "month"} for {trialPlanPreview.plan === "standard" ? "Standard" : "Pro"}, plus any applicable taxes. No charge is due now.</p>
            <div className="settings-inline-actions"><button className="button button-primary button-compact" type="button" onClick={() => void confirmTrialPlanChange()} disabled={trialPlanLoading}>{trialPlanLoading ? "Updating…" : "Confirm trial plan change"}</button><button className="settings-text-button" type="button" onClick={() => setTrialPlanPreview(null)} disabled={trialPlanLoading}>Keep current plan</button></div>
          </div>}
        </div>}
        {billingStatus?.can_manage && currentSubscription && ["active", "trialing", "past_due", "paused"].includes(currentSubscription.status) && !scheduledCancelDate && <div className="billing-action-card">
          <strong>{currentSubscription.status === "trialing" ? "Cancel your trial" : "Cancel your subscription"}</strong>
          <p>{currentSubscription.status === "trialing" ? "Canceling now prevents the trial from converting to a paid subscription." : "Cancellation stops the next renewal; access normally continues through the paid period. If you cancel within 48 hours of a successful charge, Sturdy automatically submits a full refund request. The payment provider may approve or reject it."}</p>
          {!cancellationConfirmation ? <button className="button button-secondary button-compact" type="button" onClick={() => setCancellationConfirmation(true)}>Review cancellation</button> : <div className="billing-plan-confirmation" role="group" aria-label="Confirm subscription cancellation"><p>{currentSubscription.status === "trialing" ? "Confirm to cancel this trial immediately; it will not convert to a paid subscription." : "Confirm to stop the next renewal. Any eligible refund request will be sent to the payment provider for review."}</p><div className="settings-inline-actions"><button className="button button-secondary button-compact" type="button" onClick={() => setCancellationConfirmation(false)} disabled={cancellingSubscription}>Keep plan</button><button className="button button-primary button-compact" type="button" onClick={() => void cancelSubscription()} disabled={cancellingSubscription}>{cancellingSubscription ? "Requesting cancellation…" : "Confirm cancellation"}</button></div></div>}
        </div>}
        {billingStatus && currentSubscription?.status === "canceled" && billingStatus.trial_used && <p className="billing-muted">This workspace has already used its free trial. You can rejoin on Standard or Pro without another trial.</p>}
        {billingStatus?.can_manage && (!currentSubscription || currentSubscription.status === "canceled") && <div className="billing-checkout-actions">
          {(["standard", "pro"] as const).flatMap((plan) => (["monthly", "yearly"] as const).map((interval) => {
            const checkoutKey = `${plan}-${interval}`;
            const isPro = plan === "pro";
            const unavailableYearly = interval === "yearly" && !billingStatus.annual_billing_available;
            return <button key={checkoutKey} className={`button ${isPro ? "button-primary" : "button-secondary"} button-compact`} type="button" onClick={() => void startPaddleCheckout(plan, interval)} disabled={!checkoutReady || Boolean(checkoutPlan) || unavailableYearly}>{checkoutPlan === checkoutKey ? "Opening checkout…" : `${isPro ? "Pro" : "Standard"} ${interval}`}</button>;
          }))}
          <Link className="billing-pricing-link" href="/pricing">View plan details</Link>
        </div>}
        {billingStatus && billingStatus.can_manage && (!currentSubscription || currentSubscription.status === "canceled") && !billingStatus.annual_billing_available && <p className="billing-muted">Yearly billing is unavailable until annual pricing is configured.</p>}
        {billingStatus && !billingStatus.can_manage && <p className="billing-muted">Only your workspace owner or admin can start, change, or cancel the subscription.</p>}
        {billingStatus?.checkout_environment === "live" && billingStatus.live_checkout_enabled && <p className="billing-live-gate"><span className="billing-live-gate-icon" aria-hidden="true">⚠</span><span>Live checkout is enabled. Completing it can create a real subscription and charge; review the final amount and terms carefully.</span></p>}
      </article>
      </section>
    </div>
  </div>;
}