import type { Metadata } from "next";
import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";

export const metadata: Metadata = {
  title: "AI use, provider and copyright notice",
  description: "How Sturdy-v1 uses AnyRouter and upstream AI models, and what users should review.",
};

const disclosures = [
  {
    title: "What Sturdy-v1 is",
    body: "Sturdy-v1 is the product name for Sturdy’s AI-assisted workflow design and support features. It is not a separately trained Sturdy foundation model or one fixed upstream model. Requests are routed through AnyRouter and may be handled by different upstream models as routing and availability change.",
  },
  {
    title: "What leaves Sturdy",
    body: "When you submit a workflow request, the prompt and limited instructions needed to answer it are sent to AnyRouter and the selected upstream model; workspace records, workflow history, connected-account credentials, and provider tokens are not automatically included. Separately, when an authorized staff member asks for support-ticket assistance, the selected ticket's message text is sent after redaction of common emails, phone numbers, URLs, and credential assignments. Redaction can miss things, so do not include passwords, API keys, payment data, confidential information, or sensitive personal data in prompts or tickets.",
  },
  {
    title: "Review before use",
    body: "AI output can be inaccurate, incomplete, unsafe, or unsuitable for your situation. Workflow suggestions are drafts; users must inspect and explicitly save them, configure provider destinations, and separately run saved versions. Sturdy-v1 cannot connect accounts, execute workflows, run arbitrary code, or access unlisted integrations.",
  },
  {
    title: "Copyright and other rights",
    body: "AI-generated text or workflow content is not guaranteed to be original, unique, non-infringing, or cleared for a particular use. You are responsible for reviewing outputs and ensuring your use respects applicable copyright, privacy, and other rights. Naming AnyRouter as the provider is a transparency disclosure; attribution by itself does not grant a license or prevent a copyright claim.",
  },
  {
    title: "Provider processing and training",
    body: "AnyRouter and its upstream providers may apply their own processing, retention, and model policies, which can vary by model, provider, plan, and current terms. AnyRouter’s terms describe free models and shared-key use as at-your-own-risk and provide no warranty for upstream model output. Sturdy does not promise zero data retention for those services and does not automatically train or fine-tune a Sturdy model on your prompts. Review the current provider policies before sending information.",
  },
];

export default function AIUsagePage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width ai-usage-hero">
        <p className="section-label">Clear AI boundaries</p>
        <h1>Sturdy-v1, explained.</h1>
        <p>Our AI features help draft workflow ideas and support content. This notice explains the provider relationship, data flow, review requirements, and limits of AI-generated work.</p>
      </section>
      <section className="ai-usage-list content-width" aria-label="Sturdy-v1 disclosures">
        {disclosures.map((item, index) => <article key={item.title}><span>0{index + 1}</span><div><h2>{item.title}</h2><p>{item.body}</p></div></article>)}
      </section>
      <aside className="ai-usage-provider content-width">
        <strong>Provider references</strong>
        <p>Sturdy uses AnyRouter’s OpenAI-compatible API. The `anyrouter/free` route is subject to account eligibility, upstream availability, and request limits; “free” does not mean unlimited. Provider processing is subject to the live policies and terms, which may change.</p>
        <div><Link href="https://anyrouter.dev/privacy" target="_blank" rel="noreferrer">AnyRouter privacy ↗</Link><Link href="https://anyrouter.dev/terms" target="_blank" rel="noreferrer">AnyRouter terms ↗</Link><Link href="https://anyrouter.dev/docs/guides/cline" target="_blank" rel="noreferrer">Free-route guide ↗</Link></div>
      </aside>
      <div className="info-cta content-width"><span>Want to see the workflow draft experience?</span><Link href="/login">Open Sturdy <span aria-hidden="true">↗</span></Link></div>
      <SiteFooter />
    </main>
  );
}