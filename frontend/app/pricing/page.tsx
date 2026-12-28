import type { Metadata } from "next";

import { PricingPlanCards } from "@/components/pricing-plan-cards";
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
      <PricingPlanCards />
      <p className="pricing-note content-width">Both plans include one seven-day, payment-method-required trial per organization. Cancel before the trial ends to avoid the first charge. Returning organizations can rejoin on a paid plan without another trial. App integrations marked preview are not yet runnable.</p>
      <SiteFooter />
    </main>
  );
}