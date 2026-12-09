import type { Metadata } from "next";
import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";

export const metadata: Metadata = { title: "Security" };

const controls = [
  ["Tenant-scoped records", "Every organization-owned row carries an organization identifier and is protected by Supabase Row-Level Security."],
  ["Credentials by reference", "Workflow definitions are designed to store integration references, never raw provider secrets."],
  ["Isolated execution", "Production runs are intended to execute in short-lived, resource-limited containers with a restricted code runtime."],
  ["Traceable changes", "Workflow edits create immutable versions, and workflow changes are written to an audit log."],
];

export default function SecurityPage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width">
        <p className="section-label">Security is part of the workflow</p>
        <h1>Keep each team’s work in its own lane.</h1>
        <p>Sturdy’s architecture is being built around tenant isolation, least privilege, and a useful record of what changed.</p>
      </section>
      <section className="security-list content-width">
        {controls.map(([title, detail], index) => <article key={title}><span className="feature-index">0{index + 1}</span><div><h2>{title}</h2><p>{detail}</p></div></article>)}
      </section>
      <p className="security-disclaimer content-width">Sturdy is under active development. Do not use it for sensitive production data until the deployment, sandbox, and compliance controls have been independently verified.</p>
      <div className="info-cta content-width"><span>Questions about the current security scope?</span><Link href="/signup">Explore the preview <span aria-hidden="true">↗</span></Link></div>
      <SiteFooter />
    </main>
  );
}