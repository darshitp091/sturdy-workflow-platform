import type { Metadata } from "next";
import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";

export const metadata: Metadata = { title: "Pricing" };

export default function PricingPage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width">
        <p className="section-label">Standard and Pro</p>
        <h1>Plans that grow with your workflows.</h1>
        <p>A payment method is required to start your trial; no charge today. You’ll see the exact price, currency, tax, and renewal date before you confirm anything.</p>
      </section>
      <section className="pricing-grid content-width">
        <article className="price-card">
          <p className="section-label">Standard</p>
          <h2>$49<span>/month</span></h2>
          <p>Everything you need to run essential team workflows.</p>
          <ul>
            <li>10,000 executions per month</li>
            <li>Workflow canvas and version history</li>
            <li>Execution history and step-level replay</li>
            <li>Full app integration catalog, with runnable actions clearly identified</li>
            <li>1 workspace</li>
            <li>3 total team seats, including the owner</li>
            <li>Email support</li>
          </ul>
          <div className="pricing-ai-feature">
            <h3>AI nodes — bring your own API key</h3>
            <p>Use OpenAI, Anthropic, OpenRouter, Mistral, DeepSeek, or GLM (Zhipu AI). Sturdy sends requests to your selected provider using your organization’s key; the provider may charge your account. Sturdy adds no AI-node usage fee.</p>
          </div>
          <div className="pricing-ai-feature">
            <h3>AI workflow builder</h3>
            <p>Describe an automation in plain English and get a complete draft for supported operations. <strong>1,000 prompts/month.</strong> This Sturdy-hosted AI feature uses no key from you and is metered by plan.</p>
          </div>
          <p className="plan-caveat">Exact price, currency, and tax are confirmed at checkout.</p>
          <Link className="button button-secondary" href="/signup?plan=standard">Choose Standard</Link>
        </article>
        <article className="price-card price-card-featured">
          <span className="price-badge">More room to grow</span>
          <p className="section-label">Pro</p>
          <h2>$129<span>/month</span></h2>
          <p>More capacity and support for growing teams.</p>
          <ul>
            <li>Everything in Standard, with:</li>
            <li>100,000 executions per month</li>
            <li>Unlimited workspaces</li>
            <li>Unlimited team seats</li>
            <li>Priority support queue; no response-time SLA</li>
          </ul>
          <div className="pricing-ai-feature">
            <h3>AI nodes — bring your own API key</h3>
            <p>Use OpenAI, Anthropic, OpenRouter, Mistral, DeepSeek, or GLM (Zhipu AI). Sturdy sends requests to your selected provider using your organization’s key; the provider may charge your account. Sturdy adds no AI-node usage fee.</p>
          </div>
          <div className="pricing-ai-feature">
            <h3>AI workflow builder</h3>
            <p>Describe an automation in plain English and get a complete draft for supported operations. <strong>5,000 prompts/month.</strong> This Sturdy-hosted AI feature uses no key from you and is metered by plan.</p>
          </div>
          <p className="plan-caveat">Exact price, currency, and tax are confirmed at checkout.</p>
          <Link className="button button-primary" href="/signup?plan=pro">Choose Pro</Link>
        </article>
      </section>
      <p className="pricing-note content-width">Both plans include one seven-day, payment-method-required trial per organization. Cancel before the trial ends to avoid the first charge. Returning organizations can rejoin on a paid plan without another trial. App integrations marked preview are not yet runnable.</p>
      <SiteFooter />
    </main>
  );
}