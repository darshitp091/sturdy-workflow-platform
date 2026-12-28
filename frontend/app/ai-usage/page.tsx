import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "AI use, provider and copyright notice",
  "How Sturdy’s workflow builder and customer-configured AI nodes process prompts, workflow data, providers, and generated content.",
  "/ai-usage",
);

const disclosures = [
  {
    title: "What Sturdy-v1 is",
    body: "Sturdy-v1 is the product name for Sturdy’s hosted AI workflow builder and support-assistance features. It is not a separately trained Sturdy foundation model. Separately, AI nodes in workflows use the organization’s own key for a provider and model selected by an authorized user.",
  },
  {
    title: "What leaves Sturdy",
    body: "When you request a workflow draft, your prompt and limited instructions are sent to the AI provider configured for Sturdy. When a workflow runs an AI node, its prompt and connected input data are sent to the provider selected for that node using an organization-owned key encrypted by Sturdy; the selected provider may charge the organization directly. The key is not stored in the workflow definition. Separately, when authorized staff request support-ticket assistance, selected ticket text is sent after best-effort redaction of common emails, phone numbers, URLs, and credential assignments. Redaction can miss things, so do not include passwords, API keys, payment data, confidential information, or sensitive personal data in prompts or tickets.",
  },
  {
    title: "Review before use",
    body: "AI output can be inaccurate, incomplete, unsafe, or unsuitable for your situation. Workflow-builder suggestions are drafts; users must inspect and explicitly save them, then separately run a saved version. An AI node can send its configured prompt and connected input to the selected provider when that workflow runs. Sturdy does not expose arbitrary code execution or unrestricted network requests through AI nodes.",
  },
  {
    title: "Copyright and other rights",
    body: "AI-generated text or workflow content is not guaranteed to be original, unique, non-infringing, or cleared for a particular use. You are responsible for reviewing outputs and ensuring your use respects applicable copyright, privacy, and other rights. Identifying a provider is a transparency disclosure; attribution by itself does not grant a license or prevent a copyright claim.",
  },
  {
    title: "Provider processing and training",
    body: "The Sturdy-configured AI provider, each BYO AI provider, and any upstream model providers may apply their own processing, retention, and model policies. Sturdy does not promise zero data retention or that prompts are excluded from provider model improvement. Review the selected provider’s current terms and privacy practices before sending information.",
  },
];

export default function AIUsagePage() {
  return (
    <main className="marketing-page">
      <SiteHeader />
      <section className="info-hero content-width ai-usage-hero">
        <p className="section-label">Clear AI boundaries</p>
        <h1>Sturdy-v1, explained.</h1>
        <p>The AI workflow builder, support assistance, and BYO-key workflow nodes have different providers and data flows. This notice explains those differences, review requirements, and limits of AI-generated work.</p>
      </section>
      <section className="ai-usage-list content-width" aria-label="Sturdy-v1 disclosures">
        {disclosures.map((item, index) => <article key={item.title}><span>0{index + 1}</span><div><h2>{item.title}</h2><p>{item.body}</p></div></article>)}
      </section>
      <aside className="ai-usage-provider content-width">
        <strong>Provider references</strong>
        <p>The workflow builder uses the AI service configured by Sturdy. Workflow AI nodes support organization-owned keys for OpenAI, Anthropic, OpenRouter, Mistral, DeepSeek, and GLM (Zhipu AI); the selected provider and model determine their processing and retention policies.</p>
      </aside>
      <div className="info-cta content-width"><span>Want to see the workflow draft experience?</span><Link href="/login">Open Sturdy <span aria-hidden="true">↗</span></Link></div>
      <SiteFooter />
    </main>
  );
}