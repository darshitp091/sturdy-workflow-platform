"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { initializePaddle } from "@paddle/paddle-js";
import type { Paddle } from "@paddle/paddle-js";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type Organization, type Workspace } from "@/lib/api";

type BillingStatus = {
  organization_id: string;
  plan: string;
  trial_ends_at: string;
  subscription: {
    billing_provider: string | null;
    plan: string;
    status: string;
    current_period_end: string | null;
    execution_limit: number | null;
  } | null;
  usage: { period_start: string; executions_started: number; execution_limit: number | null };
  usage_limit_pending: boolean;
  sandbox_checkout_available: boolean;
  live_checkout_enabled: false;
  checkout_disabled_reason: string | null;
};

const paddleClientToken = process.env.NEXT_PUBLIC_PADDLE_CLIENT_TOKEN ?? "";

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
  const [paddle, setPaddle] = useState<Paddle | null>(null);

  useEffect(() => {
    if (!paddleClientToken.startsWith("test_")) return;
    let active = true;
    void initializePaddle({ token: paddleClientToken, environment: "sandbox" }).then((instance) => {
      if (active && instance) setPaddle(instance);
    }).catch(() => {
      if (active) setCheckoutError("Paddle sandbox checkout could not be initialized.");
    });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    Promise.all([apiRequest<Organization[]>("/organizations", accessToken), apiRequest<Workspace[]>("/workspaces", accessToken)])
      .then(([organizations, workspaces]) => {
        if (!active) return;
        setOrganization(organizations[0] ?? null);
        setWorkspace(workspaces[0] ?? null);
        const selectedWorkspace = workspaces[0];
        if (!selectedWorkspace) {
          setBillingLoading(false);
          return;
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
  }, [accessToken]);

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

  async function startSandboxCheckout(plan: "standard" | "pro") {
    if (!accessToken || !workspace || !paddle || !billingStatus?.sandbox_checkout_available) return;
    setCheckoutPlan(plan);
    setCheckoutError("");
    setCheckoutNotice("");
    try {
      const transaction = await apiRequest<{ transaction_id: string }>("/billing/checkout", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, plan }),
      });
      paddle.Checkout.open({ transactionId: transaction.transaction_id });
      setCheckoutNotice("Paddle sandbox checkout opened. No live payment will be collected.");
    } catch (requestError) {
      setCheckoutError(requestError instanceof Error ? requestError.message : "Could not open Paddle sandbox checkout.");
    } finally {
      setCheckoutPlan("");
    }
  }

  const checkoutReady = Boolean(paddle && billingStatus?.sandbox_checkout_available);
  const trialEnd = billingStatus?.trial_ends_at ? new Date(billingStatus.trial_ends_at).toLocaleDateString() : "—";

  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Account and access</p><h1>Settings</h1><p>Organization details and account access.</p></div></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    <section className="settings-grid">
      <article className="settings-panel"><h2>Your account</h2><p>Profile details managed through Supabase Auth.</p><div className="settings-value"><span>Email</span><strong>{user?.email ?? "—"}</strong></div><div className="settings-value"><span>Authentication</span><strong>Email and Google sign-in</strong></div></article>
      <article className="settings-panel"><h2>Organization</h2><p>One organization represents a billing account. Member roles are enforced in the database.</p><div className="settings-value"><span>Name</span><strong>{organization?.name ?? "Loading…"}</strong></div><div className="settings-value"><span>Plan</span><strong>{organization?.plan ?? "trial"}</strong></div><div className="settings-value"><span>Workspace</span><strong>{workspace?.name ?? "General"}</strong></div></article>
      <article className="settings-panel"><h2>Security and compliance</h2><p>Row-level security and audit logging are included in the schema. SOC 2 and GDPR work is not represented as certified or complete.</p></article>
      <article className="settings-panel billing-settings-panel">
        <div className="billing-panel-heading"><div><h2>Billing</h2><p>Sandbox billing preview. Live charging is disabled.</p></div><button className="button button-secondary button-compact" type="button" onClick={() => void refreshBillingStatus()} disabled={billingLoading || !workspace}>{billingLoading ? "Refreshing…" : "Refresh"}</button></div>
        {billingError && <p className="billing-inline-error" role="alert">{billingError}</p>}
        {billingLoading && <p className="billing-muted">Loading plan and usage…</p>}
        {!billingLoading && billingStatus && <>
          <div className="billing-status-grid">
            <div className="settings-value"><span>Current plan</span><strong>{billingStatus.plan}</strong></div>
            <div className="settings-value"><span>Trial ends</span><strong>{trialEnd}</strong></div>
            <div className="settings-value"><span>Executions this month</span><strong>{billingStatus.usage.executions_started.toLocaleString()}</strong></div>
            <div className="settings-value"><span>Monthly execution cap</span><strong>{billingStatus.usage_limit_pending ? "Pending approval" : billingStatus.usage.execution_limit?.toLocaleString()}</strong></div>
          </div>
          {billingStatus.subscription && <p className="billing-muted">Subscription status: <strong>{billingStatus.subscription.status}</strong>{billingStatus.subscription.current_period_end ? ` · Renews or ends ${new Date(billingStatus.subscription.current_period_end).toLocaleDateString()}` : ""}</p>}
          {billingStatus.usage_limit_pending && <p className="billing-pending-note">Trial and plan usage caps are pending approval. Live checkout remains disabled until commercial limits and production prices are approved.</p>}
          {!billingStatus.sandbox_checkout_available && <p className="billing-muted">{billingStatus.checkout_disabled_reason ?? "Configure Paddle sandbox settings to enable checkout."}</p>}
          {billingStatus.sandbox_checkout_available && !paddle && <p className="billing-muted">Set <code>NEXT_PUBLIC_PADDLE_CLIENT_TOKEN</code> to a Paddle sandbox client token to open the test checkout.</p>}
        </>}
        {checkoutError && <p className="billing-inline-error" role="alert">{checkoutError}</p>}
        {checkoutNotice && <p className="billing-inline-success" role="status">{checkoutNotice}</p>}
        <div className="billing-checkout-actions">
          <button className="button button-secondary button-compact" type="button" onClick={() => void startSandboxCheckout("standard")} disabled={!checkoutReady || Boolean(checkoutPlan)}>{checkoutPlan === "standard" ? "Opening sandbox…" : "Try Standard in sandbox"}</button>
          <button className="button button-primary button-compact" type="button" onClick={() => void startSandboxCheckout("pro")} disabled={!checkoutReady || Boolean(checkoutPlan)}>{checkoutPlan === "pro" ? "Opening sandbox…" : "Try Pro in sandbox"}</button>
          <Link className="billing-pricing-link" href="/pricing">View pricing preview</Link>
        </div>
        <p className="billing-live-gate">No live checkout, production prices, or customer charges are enabled.</p>
      </article>
    </section>
  </div>;
}