import type { Metadata } from "next";
import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";

export const metadata: Metadata = { title: "Pricing" };

export default function PricingPage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width">
        <p className="section-label">Pricing preview</p>
        <h1>A simple place to start. Room to grow.</h1>
        <p>Try Sturdy for 10 days without a card. Billing is not open yet, so you can explore the product without being charged.</p>
      </section>
      <section className="pricing-grid content-width">
        <article className="price-card"><p className="section-label">Standard</p><h2>$99<span>/ month</span></h2><p>For teams moving their core automations into a dependable home.</p><ul><li>Workflow canvas and version history</li><li>Execution history and step-level errors</li><li>Organization workspaces</li></ul><p className="plan-caveat">Usage limits will be published before billing opens.</p><Link className="button button-secondary" href="/signup">Start a 10-day trial</Link></article>
        <article className="price-card price-card-featured"><span className="price-badge">Most popular</span><p className="section-label">Pro</p><h2>$199<span>/ month</span></h2><p>For teams with more workflows, people, and production needs.</p><ul><li>Everything in Standard</li><li>Higher execution limits (planned)</li><li>Priority support (planned)</li><li>Advanced access controls (planned)</li></ul><Link className="button button-primary" href="/signup">Start a 10-day trial</Link></article>
      </section>
      <p className="pricing-note content-width">We’re finishing the usage limits and billing setup before accepting paid subscriptions. Paddle sandbox checkouts, when configured, are only available to workspace owners in Settings; no live plan is charged during this preview.</p>
      <SiteFooter />
    </main>
  );
}