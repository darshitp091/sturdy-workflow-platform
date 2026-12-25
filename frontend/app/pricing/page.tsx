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
        <h1>A clear plan before you start.</h1>
        <p>Both plans include a seven-day free trial. A payment method is required through Paddle before the trial begins; no subscription price is due today. Paddle shows the actual recurring price, currency, applicable tax, and renewal schedule before you confirm.</p>
      </section>
      <section className="pricing-grid content-width">
        <article className="price-card"><p className="section-label">Standard</p><h2>Monthly plan</h2><p>For teams moving their core automations into a dependable home.</p><ul><li>Workflow canvas and version history</li><li>Execution history and step-level errors</li><li>Organization workspaces</li></ul><p className="plan-caveat">Paddle shows the exact price, currency, taxes, and renewal schedule. Execution limits will be disclosed before live subscriptions open.</p><Link className="button button-secondary" href="/signup?plan=standard">Choose Standard</Link></article>
        <article className="price-card price-card-featured"><span className="price-badge">More room to grow</span><p className="section-label">Pro</p><h2>Monthly plan</h2><p>For teams that need additional capacity when configured.</p><ul><li>Everything currently available in Standard</li><li>Higher monthly execution limit when configured</li><li>Plan-specific details displayed before enrollment</li></ul><p className="plan-caveat">Paddle shows the exact price, currency, taxes, and renewal schedule. Execution limits will be disclosed before live subscriptions open.</p><Link className="button button-primary" href="/signup?plan=pro">Choose Pro</Link></article>
      </section>
      <p className="pricing-note content-width">Unless you cancel before the trial ends, Paddle automatically charges the recurring price shown at checkout. You can cancel during the trial to avoid the first charge. A workspace can use one free trial; returning workspaces rejoin on a paid plan without another trial.</p>
      <SiteFooter />
    </main>
  );
}