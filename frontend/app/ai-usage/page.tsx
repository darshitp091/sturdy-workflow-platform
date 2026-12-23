import type { Metadata } from "next";
import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";

export const metadata: Metadata = {
  title: "AI use, provider and copyright notice",
  description: "How Sturdy-v1 uses a configured third-party AI provider, and what users should review.",
};

const disclosures = [
  {
    title: "What Sturdy-v1 is",
    body: "Sturdy-v1 is the product name for Sturdy’s AI-assisted workflow design and support features. It is not a separately trained Sturdy foundation model. Requests are sent to the third-party AI provider and model configured for the deployment; the provider and model may change.",
  },
  {
    title: "What leaves Sturdy",
    body: "When you submit a workflow request, the prompt and limited instructions needed to answer it are sent to the configured third-party AI provider; workspace records, workflow history, connected-account credentials, and provider tokens are not automatically included. Separately, when an authorized staff member asks for support-ticket assistance, the selected ticket's message text is sent after redaction of common emails, phone numbers, URLs, and credential assignments. Redaction can miss things, so do not include passwords, API keys, payment data, confidential information, or sensitive personal data in prompts or tickets.",
  },
  {
    title: "Review before use",
    body: "AI output can be inaccurate, incomplete, unsafe, or unsuitable for your situation. Workflow suggestions are drafts; users must inspect and explicitly save them, configure provider destinations, and separately run saved versions. Sturdy-v1 cannot connect accounts, execute workflows, run arbitrary code, or access unlisted integrations.",
  },
  {
    title: "Copyright and other rights",
    body: "AI-generated text or workflow content is not guaranteed to be original, unique, non-infringing, or cleared for a particular use. You are responsible for reviewing outputs and ensuring your use respects applicable copyright, privacy, and other rights. Identifying a provider is a transparency disclosure; attribution by itself does not grant a license or prevent a copyright claim.",
  },
  {
    title: "Provider processing and training",
    body: "The configured provider and any upstream model providers may apply their own processing, retention, and model policies. Sturdy does not promise zero data retention or that prompts are excluded from provider model improvement. Review the current provider policies before sending information; administrators should verify the provider's terms and privacy practices before enabling AI features.",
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
        <p>Sturdy connects to an administrator-configured OpenAI-compatible API using either the Chat Completions or Responses format. The deployment&apos;s configured provider and model determine applicable availability, pricing, processing, and retention policies.</p>
      </aside>
      <div className="info-cta content-width"><span>Want to see the workflow draft experience?</span><Link href="/login">Open Sturdy <span aria-hidden="true">↗</span></Link></div>
      <SiteFooter />
    </main>
  );
}