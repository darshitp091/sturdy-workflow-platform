import type { ReactNode } from "react";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { POLICY_EFFECTIVE_DATE } from "@/lib/legal-info";

export function LegalPage({ title, summary, children }: { title: string; summary: string; children: ReactNode }) {
  return (
    <main className="marketing-page legal-page">
      <SiteHeader />
      <section className="info-hero content-width legal-hero">
        <p className="section-label">Sturdy policies</p>
        <h1>{title}</h1>
        <p>{summary}</p>
        <p className="legal-effective-date">Effective date: {POLICY_EFFECTIVE_DATE}</p>
      </section>
      <article className="legal-document content-width">{children}</article>
      <SiteFooter />
    </main>
  );
}