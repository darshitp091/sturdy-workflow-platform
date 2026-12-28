"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { initializePaddle } from "@paddle/paddle-js";
import type { Paddle } from "@paddle/paddle-js";

import { useAuth } from "@/components/auth-provider";
import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { apiRequest, type Workspace } from "@/lib/api";
import { calculateAnnualPricing, formatUsdCents, type BillingInterval } from "@/lib/pricing";

type Plan = "standard" | "pro";
const monthlyPlanPrices = { standard: 4900, pro: 12900 } as const;
type BillingStatus = {
  plan: string;
  trial_started_at: string | null;
  trial_ends_at: string | null;
  trial_used: boolean;
  annual_billing_available: boolean;
  can_manage: boolean;
  subscription: {
    status: string;
    current_period_end: string | null;
    scheduled_cancel_at: string | null;
    billing_interval: BillingInterval | null;
  } | null;
  latest_refund_status: string | null;
  checkout_environment: "sandbox" | "live";
  checkout_available: boolean;
  checkout_disabled_reason: string | null;
};

const paddleClientToken = process.env.NEXT_PUBLIC_PADDLE_CLIENT_TOKEN ?? "";
const paddleEnvironment = process.env.NEXT_PUBLIC_PADDLE_ENVIRONMENT === "live" ? "live" : "sandbox";

export function TrialSelection({
  initialPlan,
  initialBillingInterval,
}: {
  initialPlan: Plan;
  initialBillingInterval: BillingInterval;
}) {
  const { accessToken, status: authStatus } = useAuth();
  const router = useRouter();
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [billing, setBilling] = useState<BillingStatus | null>(null);
  const [selectedPlan, setSelectedPlan] = useState<Plan>(initialPlan);
  const [selectedBillingInterval, setSelectedBillingInterval] = useState<BillingInterval>(initialBillingInterval);
  const [acceptedBillingTerms, setAcceptedBillingTerms] = useState(false);
  const [paddle, setPaddle] = useState<Paddle | null>(null);
  const [loadedForToken, setLoadedForToken] = useState<string | null>(null);
  const [startingCheckout, setStartingCheckout] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const refreshBilling = useCallback(async (selectedWorkspace: Workspace, token: string) => {
    const result = await apiRequest<BillingStatus>(
      `/billing/status?workspace_id=${encodeURIComponent(selectedWorkspace.id)}`,
      token,
    );
    setBilling(result);
    return result;
  }, []);
  const loading = authStatus === "loading" || (authStatus === "ready" && loadedForToken !== accessToken);

  useEffect(() => {
    if (authStatus !== "ready" || !accessToken) return;
    let active = true;
    void apiRequest<Workspace[]>("/workspaces", accessToken)
      .then(async (workspaces) => {
        const selectedWorkspace = workspaces[0];
        if (!selectedWorkspace) throw new Error("Your workspace is still being prepared. Refresh this page shortly.");
        const result = await refreshBilling(selectedWorkspace, accessToken);
        if (!active) return;
        setError("");
        setWorkspace(selectedWorkspace);
        const currentSubscription = result.subscription;
        const hasCurrentAccess = ["active", "trialing", "past_due", "paused"].includes(currentSubscription?.status ?? "")
          && result.latest_refund_status !== "approved";
        if (hasCurrentAccess) {
          router.replace("/dashboard");
          return;
        }
      })
      .catch((requestError: unknown) => {
        if (active) setError(requestError instanceof Error ? requestError.message : "Could not load your plan options.");
      })
      .finally(() => { if (active) setLoadedForToken(accessToken); });
    return () => { active = false; };
  }, [accessToken, authStatus, refreshBilling, router]);

  useEffect(() => {
    if (!accessToken || !workspace || !paddleClientToken) return;
    const expectedPrefix = paddleEnvironment === "live" ? "live_" : "test_";
    if (!paddleClientToken.startsWith(expectedPrefix)) return;
    let active = true;
    void initializePaddle({
      token: paddleClientToken,
      environment: paddleEnvironment === "live" ? "production" : "sandbox",
      eventCallback: (event) => {
        if (event.name !== "checkout.completed") return;
        setNotice("Payment method confirmed. Syncing your trial status…");
        void (async () => {
          for (let attempt = 0; attempt < 8; attempt += 1) {
            await new Promise((resolve) => window.setTimeout(resolve, 1500));
            try {
              const result = await refreshBilling(workspace, accessToken);
              if (["trialing", "active"].includes(result.subscription?.status ?? "")) {
                router.replace("/dashboard");
                return;
              }
            } catch {
              continue;
            }
          }
          setNotice("Checkout completed. Your subscription is still syncing; refresh this page in a moment.");
        })();
      },
    }).then((instance) => { if (active && instance) setPaddle(instance); })
      .catch(() => { if (active) setError(`${paddleEnvironment === "live" ? "Live" : "Preview"} checkout could not be initialized.`); });
    return () => { active = false; };
  }, [accessToken, refreshBilling, router, workspace]);

  async function startCheckout() {
    if (!accessToken || !workspace || !billing?.checkout_available || !paddle || !acceptedBillingTerms) return;
    if (selectedBillingInterval === "yearly" && !billing.annual_billing_available) {
      setError("Yearly billing is not configured yet. Choose monthly billing or try again later.");
      return;
    }
    if (billing.checkout_environment !== paddleEnvironment) {
      setError("The checkout environment does not match the backend. Checkout is blocked.");
      return;
    }
    if (billing.checkout_environment === "live" && !window.confirm("This opens live checkout. Review the displayed recurring price, tax, and trial terms carefully; completing checkout authorizes future automatic billing.")) return;
    setStartingCheckout(true);
    setError("");
    setNotice("");
    try {
      const transaction = await apiRequest<{ transaction_id: string }>("/billing/checkout", accessToken, {
        method: "POST",
        body: JSON.stringify({ workspace_id: workspace.id, plan: selectedPlan, billing_interval: selectedBillingInterval }),
      });
      paddle.Checkout.open({ transactionId: transaction.transaction_id });
      setNotice(billing.trial_used
        ? "Review the plan price and renewal terms before confirming your subscription."
        : `Your payment provider will collect your payment method. No charge is due during the seven-day trial; the displayed ${selectedBillingInterval === "yearly" ? "annual" : "monthly"} price will be charged when the trial ends unless you cancel first.`);
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : `Could not open ${billing.checkout_environment} checkout.`);
    } finally {
      setStartingCheckout(false);
    }
  }

  const trialUsed = billing?.trial_used ?? false;
  const canceledSubscription = billing?.subscription?.status === "canceled";
  const refundApprovedBeforeCancellation = billing?.latest_refund_status === "approved" && !canceledSubscription;
  const checkoutReady = Boolean(
    billing?.can_manage
    &&
    billing?.checkout_available
    && (selectedBillingInterval !== "yearly" || billing.annual_billing_available)
    && billing.checkout_environment === paddleEnvironment
    && paddle,
  );

  return (
    <main className="marketing-page trial-selection-page">
      <SiteHeader />
      <section className="info-hero content-width">
        <p className="section-label">Your Sturdy plan</p>
        <h1>{trialUsed ? "Choose how you want to continue." : "Choose your seven-day trial plan."}</h1>
        <p>
          {trialUsed
            ? "This workspace has already used its free trial. You can rejoin on either plan without starting another trial."
            : "Choose Standard or Pro. A payment method is required before the trial begins; no charge is due today, and the selected recurring price is shown before you confirm."}
        </p>
      </section>
      <section className="trial-selection-content content-width" aria-label="Choose a plan">
        {authStatus === "signed-out" && <div className="trial-status-card"><h2>Sign in to choose a plan</h2><p>Your plan selection is attached to your Sturdy workspace.</p><Link className="button button-primary" href={`/login?${new URLSearchParams({ next: `/trial?plan=${selectedPlan}&billing_interval=${selectedBillingInterval}` }).toString()}`}>Sign in</Link></div>}
        {authStatus === "unconfigured" && <p className="trial-error" role="alert">Sign-in is not configured for this deployment. Contact support or try again later.</p>}
        {authStatus === "error" && <p className="trial-error" role="alert">Your sign-in session could not be restored. <Link href={`/login?${new URLSearchParams({ next: `/trial?plan=${selectedPlan}&billing_interval=${selectedBillingInterval}` }).toString()}`}>Sign in again</Link>.</p>}
        {loading && <p className="trial-status-card" role="status">Loading your workspace and available plans…</p>}
        {error && <p className="trial-error" role="alert">{error}</p>}
        {!loading && refundApprovedBeforeCancellation && <div className="trial-status-card" role="status"><h2>Refund approved</h2><p>Your payment provider approved the refund, so workspace access is paused. Your cancellation remains in effect. Once the subscription is confirmed as canceled, you can rejoin on a paid plan without another trial.</p></div>}
        {!loading && billing?.latest_refund_status === "approved" && canceledSubscription && <p className="trial-notice" role="status">The payment provider approved the refund and this subscription is canceled. Choose a paid plan below to rejoin without another trial.</p>}
        {!loading && billing && !billing.can_manage && !["active", "trialing", "past_due", "paused"].includes(billing.subscription?.status ?? "") && <div className="trial-status-card"><h2>Your workspace owner will choose a plan</h2><p>You joined an existing workspace. Ask its owner or admin to set up billing before starting or changing a subscription.</p><Link className="button button-secondary" href="/dashboard">Open workspace</Link></div>}
        {!loading && billing && billing.can_manage && !refundApprovedBeforeCancellation && !["active", "trialing", "past_due", "paused"].includes(billing.subscription?.status ?? "") && <>
          <div className="trial-plan-grid">
            {(["standard", "pro"] as const).map((plan) => (
              <button
                key={plan}
                type="button"
                className={`trial-plan-card ${selectedPlan === plan ? "trial-plan-card-selected" : ""}`}
                aria-pressed={selectedPlan === plan}
                onClick={() => { setSelectedPlan(plan); setAcceptedBillingTerms(false); }}
              >
                {plan === "pro" && <span className="trial-plan-badge">More room to grow</span>}
                <span className="section-label">{plan === "standard" ? "Standard" : "Pro"}</span>
                <strong>{plan === "standard" ? "For essential workflows" : "For growing teams"}</strong>
                <span>{selectedBillingInterval === "yearly"
                  ? `${formatUsdCents(calculateAnnualPricing(monthlyPlanPrices[plan]).annualTotalCents)} billed yearly after the trial.`
                  : `${formatUsdCents(monthlyPlanPrices[plan])} billed monthly after the trial.`}</span>
                <span className="trial-plan-action">{selectedPlan === plan ? "Selected" : `Choose ${plan === "standard" ? "Standard" : "Pro"}`}</span>
              </button>
            ))}
          </div>
          <fieldset className="trial-interval-picker">
            <legend>Billing frequency</legend>
            <label className={selectedBillingInterval === "monthly" ? "is-selected" : ""}>
              <input type="radio" name="trial-billing-interval" value="monthly" checked={selectedBillingInterval === "monthly"} onChange={() => { setSelectedBillingInterval("monthly"); setAcceptedBillingTerms(false); }} />
              Monthly · {formatUsdCents(monthlyPlanPrices[selectedPlan])} billed monthly
            </label>
            <label className={`${selectedBillingInterval === "yearly" ? "is-selected" : ""}${billing.annual_billing_available ? "" : " is-disabled"}`}>
              <input type="radio" name="trial-billing-interval" value="yearly" checked={selectedBillingInterval === "yearly"} disabled={!billing.annual_billing_available} onChange={() => { setSelectedBillingInterval("yearly"); setAcceptedBillingTerms(false); }} />
              {formatUsdCents(calculateAnnualPricing(monthlyPlanPrices[selectedPlan]).equivalentMonthlyCents)}/month · {formatUsdCents(calculateAnnualPricing(monthlyPlanPrices[selectedPlan]).annualTotalCents)} billed yearly · save 20%
            </label>
          </fieldset>
          {!billing.annual_billing_available && <p className="trial-muted">Annual checkout is not configured yet. Monthly billing is available; yearly checkout will appear once the annual prices are set up.</p>}
          <div className="trial-billing-disclosure">
            {trialUsed ? (
              <p>This workspace has already used its free trial. The selected paid plan’s amount, currency, and renewal terms will be shown before checkout. {selectedBillingInterval === "yearly" ? "The selected plan renews annually." : "The selected plan renews monthly."} No new seven-day trial will start.</p>
            ) : (
              <p>Your free trial lasts seven days from the confirmed subscription start. Unless you cancel before it ends, your payment provider will automatically charge the {selectedBillingInterval === "yearly" ? "annual" : "monthly"} recurring price shown at checkout and continue renewing on that schedule. You can cancel during the trial to avoid the first charge.</p>
            )}
            <label className="trial-billing-consent">
              <input type="checkbox" checked={acceptedBillingTerms} onChange={(event) => setAcceptedBillingTerms(event.target.checked)} />
              <span>{trialUsed ? "I understand the selected plan’s recurring price and renewal terms will be shown before I confirm." : `I understand that the payment method I provide will be charged the ${selectedBillingInterval === "yearly" ? "annual" : "monthly"} recurring price shown at checkout when the seven-day trial ends unless I cancel before then.`}</span>
            </label>
            <p className="trial-payment-note">Payment details are entered securely with our payment provider, not Sturdy. The provider stores the payment method. Read our <Link href="/terms" target="_blank">Terms</Link>, <Link href="/privacy" target="_blank">Privacy Policy</Link>, and <Link href="/refunds" target="_blank">Refund and Cancellation Policy</Link>.</p>
            <button className="button button-primary trial-start-button" type="button" onClick={() => void startCheckout()} disabled={!checkoutReady || !acceptedBillingTerms || startingCheckout || loading}>
              {startingCheckout ? "Preparing checkout…" : trialUsed ? `Continue with ${selectedPlan === "standard" ? "Standard" : "Pro"} ${selectedBillingInterval === "yearly" ? "yearly" : "monthly"}` : `Start seven-day ${selectedPlan === "standard" ? "Standard" : "Pro"} trial`}
            </button>
            {!billing.checkout_available && <p className="trial-muted">Checkout is not configured yet. {billing.checkout_disabled_reason ?? "Please try again later."}</p>}
            {billing.checkout_available && !paddleClientToken && <p className="trial-muted">Checkout client configuration is not available in this frontend yet.</p>}
            {billing.checkout_available && paddleClientToken && !paddle && billing.checkout_environment === paddleEnvironment && <p className="trial-muted">Connecting to checkout…</p>}
            {billing.checkout_available && billing.checkout_environment !== paddleEnvironment && <p className="trial-error">Frontend and backend checkout modes do not match; checkout is blocked.</p>}
          </div>
        </>}
        {notice && <p className="trial-notice" role="status">{notice}</p>}
        {!loading && billing && <button className="trial-refresh" type="button" onClick={() => workspace && accessToken && void refreshBilling(workspace, accessToken).catch((requestError: unknown) => setError(requestError instanceof Error ? requestError.message : "Could not refresh billing status."))}>Refresh plan status</button>}
      </section>
      <SiteFooter />
    </main>
  );
}