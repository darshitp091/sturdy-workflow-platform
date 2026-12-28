"use client";

import Link from "next/link";
import { useState } from "react";

import { buildSignupPlanHref, calculateAnnualPricing, formatUsdCents, type BillingInterval, type PricingPlan } from "@/lib/pricing";

const plans: {
  id: PricingPlan;
  name: string;
  monthlyPriceCents: number;
  summary: string;
  features: string[];
  promptAllowance: string;
}[] = [
  {
    id: "standard",
    name: "Standard",
    monthlyPriceCents: 4900,
    summary: "Everything you need to run essential team workflows.",
    features: [
      "10,000 executions per month",
      "Workflow canvas and version history",
      "Execution history and step-level replay",
      "Full app integration catalog, with runnable actions clearly identified",
      "1 workspace",
      "3 total team seats, including the owner",
      "Email support",
    ],
    promptAllowance: "1,000 prompts/month.",
  },
  {
    id: "pro",
    name: "Pro",
    monthlyPriceCents: 12900,
    summary: "More capacity and support for growing teams.",
    features: [
      "Everything in Standard, with:",
      "100,000 executions per month",
      "Unlimited workspaces",
      "Unlimited team seats",
      "Priority support queue; no response-time SLA",
    ],
    promptAllowance: "5,000 prompts/month.",
  },
];

export function PricingPlanCards() {
  const [billingInterval, setBillingInterval] = useState<BillingInterval>("monthly");

  return (
    <>
      <fieldset className="pricing-period-picker">
        <legend>Billing frequency</legend>
        <div className="pricing-period-options">
          <label className={billingInterval === "monthly" ? "is-selected" : ""}>
            <input
              type="radio"
              name="pricing-interval"
              value="monthly"
              checked={billingInterval === "monthly"}
              onChange={() => setBillingInterval("monthly")}
            />
            Monthly
          </label>
          <label className={billingInterval === "yearly" ? "is-selected" : ""}>
            <input
              type="radio"
              name="pricing-interval"
              value="yearly"
              checked={billingInterval === "yearly"}
              onChange={() => setBillingInterval("yearly")}
            />
            Yearly <span className="pricing-savings-badge">Save 20%</span>
          </label>
        </div>
      </fieldset>
      <section className="pricing-grid content-width" aria-label={`${billingInterval} plans`}>
        {plans.map((plan) => {
          const annualPricing = calculateAnnualPricing(plan.monthlyPriceCents);
          const displayedMonthlyCents = billingInterval === "yearly"
            ? annualPricing.equivalentMonthlyCents
            : plan.monthlyPriceCents;

          return (
            <article className={`price-card${plan.id === "pro" ? " price-card-featured" : ""}`} key={plan.id}>
              {plan.id === "pro" && <span className="price-badge">More room to grow</span>}
              <p className="section-label">{plan.name}</p>
              <h2>{formatUsdCents(displayedMonthlyCents)}<span>/month</span></h2>
              {billingInterval === "yearly" && <p className="pricing-annual-total">{formatUsdCents(annualPricing.annualTotalCents)} billed annually · save {formatUsdCents(annualPricing.savingsCents)} per year</p>}
              <p>{plan.summary}</p>
              <ul>
                {plan.features.map((feature) => <li key={feature}>{feature}</li>)}
              </ul>
              <div className="pricing-ai-feature">
                <h3>AI nodes — bring your own API key</h3>
                <p>Use OpenAI, Anthropic, OpenRouter, Mistral, DeepSeek, or GLM (Zhipu AI). Sturdy sends requests to your selected provider using your organization’s key; the provider may charge your account. Sturdy adds no AI-node usage fee.</p>
              </div>
              <div className="pricing-ai-feature">
                <h3>AI workflow builder</h3>
                <p>Describe an automation in plain English and get a complete draft for supported operations. <strong>{plan.promptAllowance}</strong> This Sturdy-hosted AI feature uses no key from you and is metered by plan.</p>
              </div>
              <p className="plan-caveat">Exact price, currency, and tax are confirmed at checkout.</p>
              <Link className={`button ${plan.id === "pro" ? "button-primary" : "button-secondary"}`} href={buildSignupPlanHref(plan.id, billingInterval)}>
                Choose {plan.name} {billingInterval === "yearly" ? "yearly" : "monthly"}
              </Link>
            </article>
          );
        })}
      </section>
    </>
  );
}