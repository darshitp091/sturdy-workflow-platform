import Link from "next/link";

import { SiteHeader, SiteFooter } from "@/components/site-chrome";

const assurances = [
  { title: "Runs stay isolated", detail: "A run gets its own limits and execution boundary." },
  { title: "Changes stay traceable", detail: "Every save creates a version you can inspect." },
  { title: "Failures stay useful", detail: "See the step, input, and error—not a mystery stack." },
];

export default function Home() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="landing-hero content-width">
        <div className="landing-copy">
          <p className="hero-kicker"><span className="signal-dot" /> Workflow automation for production work</p>
          <h1>Keep the workflows your business depends on <span>steady.</span></h1>
          <p className="hero-description">
            Build, inspect, and run critical automations in one place. Sturdy is designed for teams
            that need to know what happened—and trust what happens next.
          </p>
          <div className="hero-actions">
            <Link className="button button-primary" href="/signup">Create your workspace</Link>
            <Link className="button button-quiet" href="/security">How we protect runs <span aria-hidden="true">↗</span></Link>
          </div>
          <p className="hero-note">10-day trial · No card to start · Your work stays yours</p>
        </div>

        <div className="workflow-preview" aria-label="Illustration of an automation and its execution trace">
          <div className="preview-topline"><span>Workflow / New lead follow-up</span><span className="preview-state"><i /> Ready</span></div>
          <div className="preview-body">
            <div className="preview-canvas">
              <div className="canvas-grid" aria-hidden="true" />
              <div className="preview-node node-trigger"><span className="node-glyph">◷</span><span><b>New row</b><small>Google Sheets</small></span><i /></div>
              <div className="preview-wire" aria-hidden="true" />
              <div className="preview-node node-action"><span className="node-glyph">✦</span><span><b>Summarize lead</b><small>AI · OpenAI</small></span><i /></div>
              <div className="preview-wire wire-last" aria-hidden="true" />
              <div className="preview-node node-send"><span className="node-glyph">↗</span><span><b>Notify sales</b><small>Slack message</small></span><i /></div>
            </div>
            <div className="preview-run">
              <div className="run-heading"><span>Sample run</span><span className="run-success"><i /> Completed</span></div>
              <div className="run-line"><span className="run-check">✓</span><span>Trigger received</span><time>09:42:08</time></div>
              <div className="run-line"><span className="run-check">✓</span><span>Lead summarized</span><time>09:42:09</time></div>
              <div className="run-line"><span className="run-check">✓</span><span>Message delivered</span><time>09:42:10</time></div>
            </div>
          </div>
          <div className="preview-caption"><span>Execution trace</span><span>3 steps · 1.8 sec</span></div>
        </div>
      </section>

      <section className="assurance-strip content-width" aria-label="Platform principles">
        {assurances.map((item) => (
          <article className="assurance-item" key={item.title}>
            <span className="assurance-mark" aria-hidden="true">✓</span>
            <div><h2>{item.title}</h2><p>{item.detail}</p></div>
          </article>
        ))}
      </section>

      <section className="landing-section content-width" id="product">
        <div className="section-intro">
          <p className="section-label">Made for the real world</p>
          <h2>When an automation matters, the details matter.</h2>
        </div>
        <div className="feature-list">
          <article><span className="feature-index">01</span><div><h3>Build visually, keep it legible</h3><p>Lay out triggers and actions on a focused canvas, then keep every change in a version history.</p></div></article>
          <article><span className="feature-index">02</span><div><h3>Find the exact step that failed</h3><p>Follow each run from input to output with step-level status and actionable errors.</p></div></article>
          <article><span className="feature-index">03</span><div><h3>Keep customer data in its lane</h3><p>Organization-scoped access and isolated execution are foundations, not premium extras.</p></div></article>
        </div>
      </section>

      <section className="closing-band content-width">
        <div><p className="section-label">Start with one workflow</p><h2>Make your next run a little less uncertain.</h2></div>
        <Link className="button button-primary" href="/signup">Build your first workflow</Link>
      </section>
      <SiteFooter />
    </main>
  );
}