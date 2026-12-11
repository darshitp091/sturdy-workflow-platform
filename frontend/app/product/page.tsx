import type { Metadata } from "next";
import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { WorkflowPreview } from "@/components/workflow-preview";

export const metadata: Metadata = { title: "Product" };

const capabilities = [
  { title: "Build a readable flow", detail: "Arrange a trigger and its actions on one focused canvas. Keep the structure clear as workflows change." },
  { title: "Follow every run", detail: "See execution status, step timing, and the inputs or outputs that explain what happened." },
  { title: "Keep changes traceable", detail: "Save immutable workflow versions so a run has a clear definition behind it." },
];

export default function ProductPage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width product-hero">
        <p className="section-label">A clearer way to automate</p>
        <h1>One flow, from the first trigger to the final step.</h1>
        <p>Design the handoff, follow each run, and keep the version behind it close at hand.</p>
      </section>
      <section className="product-demo content-width" aria-label="Example workflow and execution trace">
        <WorkflowPreview />
        <div className="product-capabilities">
          {capabilities.map((item, index) => <article key={item.title}><span className="feature-index">0{index + 1}</span><div><h2>{item.title}</h2><p>{item.detail}</p></div></article>)}
        </div>
      </section>
      <section className="closing-band content-width">
        <div><p className="section-label">Start with one workflow</p><h2>See how Sturdy fits your team’s work.</h2></div>
        <Link className="button button-primary" href="/signup">Create your workspace</Link>
      </section>
      <SiteFooter />
    </main>
  );
}