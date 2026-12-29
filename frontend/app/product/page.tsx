import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { WorkflowPreview } from "@/components/workflow-preview";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "Visual workflows and AI-assisted automation",
  "See how Sturdy drafts supported workflows, identifies runnable connected-app actions, and keeps execution details traceable.",
  "/product",
);

const capabilities = [
  { title: "Build a readable flow", detail: "Arrange a trigger and its actions on one focused canvas. Keep the structure clear as workflows change." },
  { title: "Follow every run", detail: "See execution status, step timing, and the inputs or outputs that explain what happened." },
  { title: "Keep changes traceable", detail: "Save immutable workflow versions so a run has a clear definition behind it." },
];

const productAnswers = [
  {
    question: "What is Sturdy?",
    answer: "Sturdy is a workflow automation platform for teams. It brings the workflow canvas, version history, and execution details together so people can review how an automation is structured and what happened when it ran.",
  },
  {
    question: "Can every app in the catalog run in a workflow?",
    answer: "No. The catalog can include apps that are connectable or in preview. Only actions marked runnable in the product are available to execute; a catalog listing alone is not a promise of executable support.",
  },
  {
    question: "Which workflow actions does Sturdy support?",
    answer: "The current action contracts include Gmail send email; Google Sheets append and read rows; Slack send message; Google Calendar create event; Notion create page; Airtable create record; Telegram and Discord send messages; Stripe create customer or payment link; and Supabase REST insert or bounded read. Generic HTTP is limited to administrator-approved HTTPS hosts and GET or POST. Actual availability depends on backend configuration, provider setup, and workspace connections; the editor shows each action’s status.",
  },
  {
    question: "Can a workflow use data from an earlier step?",
    answer: "Yes, on settings that the editor marks as supporting data mapping. Use an explicit JSON Pointer to read from the directly connected previous step’s output; there is no general expression language or arbitrary code. If a referenced output field is missing, that step fails safely. The AI builder asks for clarification rather than inventing an unknown output field.",
  },
  {
    question: "Does the AI workflow builder run the workflow it creates?",
    answer: "No. The builder produces a draft for supported operations. A user must review it and take separate actions to save and run a workflow.",
  },
  {
    question: "How are AI workflow nodes different from the AI builder?",
    answer: "The Sturdy-hosted builder uses a monthly plan allowance and receives your written request plus the supported-node and workspace connection-status context; it does not read connected app records. AI nodes inside workflows use an organization-managed key for the provider selected by the customer, and that provider may charge the organization directly.",
  },
  {
    question: "Who can manage AI provider keys?",
    answer: "Organization owners and admins can add or remove provider keys in Sturdy settings. Keys are encrypted by the backend and are not stored in workflow definitions; the selected AI provider receives the configured prompt and connected workflow input when that node runs.",
  },
];

export default function ProductPage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width product-hero">
        <p className="section-label">A clearer way to automate</p>
        <h1>One flow, from the first trigger to the final step.</h1>
        <p>Sturdy is a workflow automation platform for teams: design the handoff, review each run, and keep the workflow version behind it close at hand.</p>
      </section>
      <section className="product-demo content-width" aria-label="Example workflow and execution trace">
        <WorkflowPreview />
        <div className="product-capabilities">
          {capabilities.map((item, index) => <article key={item.title}><span className="feature-index">0{index + 1}</span><div><h2>{item.title}</h2><p>{item.detail}</p></div></article>)}
        </div>
      </section>
      <section className="product-answers content-width" aria-labelledby="product-answers-title">
        <p className="section-label">Straight answers</p>
        <h2 id="product-answers-title">How Sturdy workflows work</h2>
        <div className="product-capabilities">
          {productAnswers.map((item, index) => <article key={item.question}><span className="feature-index">0{index + 1}</span><div><h3>{item.question}</h3><p>{item.answer}</p></div></article>)}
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