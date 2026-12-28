import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "Security and product safeguards",
  "Read about Sturdy’s tenant isolation, credential handling, workflow execution boundaries, audit history, and current security limitations.",
  "/security",
);

const controls = [
  { title: "Tenant-scoped records", detail: "Every organization-owned row carries an organization identifier and is protected by Supabase Row-Level Security.", icon: "lock" },
  { title: "Credentials by reference", detail: "Workflow definitions are designed to store integration references, never raw provider secrets.", icon: "key" },
  { title: "Isolated execution", detail: "Production runs are intended to execute in short-lived, resource-limited containers with a restricted code runtime.", icon: "container" },
  { title: "Traceable changes", detail: "Workflow edits create immutable versions, and workflow changes are written to an audit log.", icon: "audit" },
];

function SecurityIcon({ kind }: { kind: string }) {
  if (kind === "lock") return <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><rect x="5" y="10" width="14" height="11" rx="2" /><path d="M8 10V7a4 4 0 0 1 8 0v3M12 14v3" /></svg>;
  if (kind === "key") return <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><circle cx="8" cy="15" r="4" /><path d="m11 12 8-8 2 2-2 2 2 2-3 3-2-2-3 3" /></svg>;
  if (kind === "container") return <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="m12 3 8 4.5v9L12 21l-8-4.5v-9L12 3Z" /><path d="m4.5 7.8 7.5 4.3 7.5-4.3M12 12v8.5" /></svg>;
  return <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 3h8l4 4v14H6z" /><path d="M14 3v5h5M9 13h6M9 17h6" /></svg>;
}

export default function SecurityPage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width">
        <p className="section-label">Trust starts with clear boundaries</p>
        <h1>Every team’s work belongs in its own lane.</h1>
        <p>Sturdy is being built with tenant isolation, least privilege, and a readable record of what changed. The safeguards are still under active development and verification.</p>
      </section>
      <section className="security-list content-width">
        {controls.map(({ title, detail, icon }) => <article key={title}><span className="security-icon"><SecurityIcon kind={icon} /></span><div><h2>{title}</h2><p>{detail}</p></div></article>)}
      </section>
      <aside className="security-disclaimer content-width" role="note"><span className="warning-symbol" aria-hidden="true">!</span><div><strong>Under active development</strong><p>Do not use Sturdy for sensitive production data until deployment, sandbox, and compliance controls have been independently verified.</p></div></aside>
      <div className="info-cta content-width"><span>Questions about the current security scope?</span><Link href="/signup">Explore the preview <span aria-hidden="true">↗</span></Link></div>
      <SiteFooter />
    </main>
  );
}