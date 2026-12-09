import type { Metadata } from "next";
import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";

export const metadata: Metadata = { title: "Pricing" };

export default function PricingPage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width">
        <p className="section-label">Straightforward plans</p>
        <h1>Production-ready from day one.</h1>
        <p>Start with a 10-day trial. No card is required. Choose a plan when you’re ready to keep running workflows.</p>
      </section>
      <section className="pricing-grid content-width">
        <article className="price-card"><p className="section-label">Standard</p><h2>$99<span>/ month</span></h2><p>For teams moving their core automations into a dependable home.</p><ul><li>Workflow canvas and version history</li><li>Execution history and step-level errors</li><li>Organization workspaces</li><li>Usage limits to be published before billing opens</li></ul><Link className="button button-secondary" href="/signup">Start a 10-day trial</Link></article>
        <article className="price-card price-card-featured"><p className="section-label">Pro</p><h2>$199<span>/ month</span></h2><p>For teams with more workflows, people, and production needs.</p><ul><li>Everything in Standard</li><li>Higher execution limits</li><li>Priority support</li><li>SSO included</li></ul><Link className="button button-primary" href="/signup">Start a 10-day trial</Link></article>
      </section>
      <p className="pricing-note content-width">We’re finishing the usage limits and billing setup before accepting paid subscriptions. No plan is charged during this preview.</p>
      <SiteFooter />
    </main>
  );
}