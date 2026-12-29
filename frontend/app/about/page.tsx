import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "About the Sturdy workflow platform",
  "Sturdy is a workflow automation platform centered on visual design, reviewable AI-assisted drafts, connected actions, and traceable execution history.",
  "/about",
);

const principles = [
  {
    title: "Make workflows understandable",
    detail: "Sturdy puts a workflow’s steps on a visual canvas and keeps saved versions connected to execution history.",
  },
  {
    title: "Keep people in control",
    detail: "The AI workflow builder creates a draft for supported operations. People review and choose separately whether to save or run it.",
  },
  {
    title: "Show what is actually available",
    detail: "Connected-app listings can include preview-only providers. The workspace editor marks action readiness, and an app listing alone does not promise that every action can run.",
  },
];

export default function AboutPage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width">
        <p className="section-label">About Sturdy</p>
        <h1>Workflow automation built to be clear and reviewable.</h1>
        <p>Sturdy helps teams design visual workflows, create reviewable AI-assisted drafts for supported actions, and inspect what happened at each execution step.</p>
      </section>
      <section className="product-answers content-width" aria-labelledby="about-principles-title">
        <p className="section-label">Product principles</p>
        <h2 id="about-principles-title">Clarity before automation</h2>
        <div className="product-capabilities">
          {principles.map((item, index) => (
            <article key={item.title}>
              <span className="feature-index">0{index + 1}</span>
              <div><h3>{item.title}</h3><p>{item.detail}</p></div>
            </article>
          ))}
        </div>
      </section>
      <section className="closing-band content-width">
        <div><p className="section-label">Explore the product</p><h2>See how Sturdy workflows are designed.</h2></div>
        <Link className="button button-primary" href="/product">Read the product overview</Link>
      </section>
      <SiteFooter />
    </main>
  );
}