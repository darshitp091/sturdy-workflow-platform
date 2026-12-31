import Link from "next/link";

import { LegalPage } from "@/components/legal-page";
import { LEGAL_OPERATOR_ADDRESS, LEGAL_OPERATOR_NAME, POLICY_EFFECTIVE_DATE, SUPPORT_EMAIL } from "@/lib/legal-info";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "Privacy Policy",
  "How Sturdy collects, uses, stores, and shares account, workflow, integration, billing, AI, and technical data, and how to contact us about privacy requests.",
  "/privacy",
);

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy Policy" summary="This policy describes the personal data Sturdy processes, why it is used, which service providers may receive it, and how to contact us about privacy requests.">
      <p><strong>Effective date: {POLICY_EFFECTIVE_DATE}.</strong> Sturdy is operated by {LEGAL_OPERATOR_NAME}, an individual and not a registered company, at {LEGAL_OPERATOR_ADDRESS}. For privacy requests, write to <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>.</p>

      <h2>1. Data we process</h2>
      <ul>
        <li><strong>Account and workspace data:</strong> name, email address, authentication identifiers, workspace and organization names, membership roles, and account settings.</li>
        <li><strong>Workflow and execution data:</strong> workflow definitions and versions, configuration, run status, timestamps, step outputs, and errors needed to provide the workflow service and history.</li>
        <li><strong>Integration data:</strong> provider and connection identifiers, connection status, and information needed to route actions. Connected-account credentials are managed through the integration provider; do not put credentials in workflow fields or support messages.</li>
        <li><strong>Support data:</strong> messages, attachments, and information you choose to provide when contacting support.</li>
        <li><strong>Billing data:</strong> Customer, subscription, transaction, plan, payment-status, and refund-status identifiers and records from our payment provider. The provider collects and processes payment details at checkout; Sturdy does not receive or store full payment-card numbers or security codes.</li>
        <li><strong>Technical and security data:</strong> service logs, error and performance data, request metadata, and security events used to operate and protect Sturdy.</li>
      </ul>

      <h2>2. How we use data</h2>
      <p>We use this information to create and secure accounts, provide workspaces and workflow features, connect integrations you request, record runs, administer billing and cancellations, answer support requests, prevent misuse, troubleshoot failures, and meet legal obligations. We use account and technical data only for these purposes and other purposes disclosed when we collect it.</p>

      <h2>3. AI-assisted features</h2>
      <p>When you request an AI workflow draft, the prompt and limited product context needed to answer it are sent to the AI provider configured for Sturdy. When an AI node runs, its prompt and connected workflow input are sent to the selected provider using an organization-owned key encrypted by Sturdy; the provider may charge that organization. The key is not stored in the workflow definition. Selected support-ticket text may also be sent to the configured AI provider when authorized staff request assistance. Redaction may miss sensitive content, so do not include passwords, API keys, payment details, confidential information, or sensitive personal data in prompts or support tickets.</p>
      <p>Workflow-builder AI results are drafts and are not automatically saved or executed. AI-node outputs are created only when a user runs a workflow that contains such a node. Each selected AI provider and any upstream model providers have their own processing and retention terms. Sturdy does not promise zero retention or that provider prompts are excluded from model improvement. Review the <Link href="/ai-usage">AI use notice</Link> before using AI features.</p>

      <h2>4. Service providers and sharing</h2>
      <p>We share data only as needed to provide the service, respond to you, protect Sturdy, or comply with law. Providers may include Supabase for authentication and database hosting; Vercel for the website; Render for the API and workflow services; Nango and connected providers for integrations; our payment provider for checkout, subscription management, and payment processing; the configured AI provider when you use AI features; and Resend or Sentry when those services are configured for email or diagnostics.</p>
      <p>We use Vercel Web Analytics and Speed Insights to understand visits to public website pages and measure page performance. These tools may process page paths, referrers, browser and device details, approximate location, network information, and performance measurements. We filter Vercel analytics events from authenticated workspace, billing, checkout, and account-recovery routes, and remove query strings and fragments from the public-page URLs sent to those tools.</p>
      <p>We also load our Google Tag Manager container to manage website tags. The container ID is not a Google Analytics measurement ID; whether Google Analytics collects data depends on the tags and settings published in that container. Configured Google tags may process page-view, browser/device, referrer, and online identifier or cookie data under Google’s own terms. We do not intend to send workflow contents, AI prompts, credentials, or payment details to analytics tags. Do not configure tags to collect such information.</p>
      <p>People in your workspace may see shared workspace data according to their assigned role. A connected provider receives the information necessary for the actions you configure. Providers process information under their own terms and may act from locations outside India.</p>

      <h2>5. International processing</h2>
      <p>Sturdy’s current infrastructure includes Supabase hosting in Australia and Render services in Singapore. Vercel, our payment provider, Nango, connected providers, and the configured AI provider may process data in other countries as part of their services. International transfers and safeguards depend on each provider and applicable law. We will update this notice if our material service providers or data flows change.</p>

      <h2>6. Retention and security</h2>
      <p>We retain account, workflow, support, billing, and technical data for as long as needed to provide the service, maintain security and audit records, resolve disputes, and meet legal or accounting obligations. Different records have different retention needs; provider backups may persist for a limited period after deletion. Contact us to ask about a specific category or request deletion.</p>
      <p>We use access controls and technical safeguards designed to protect data, but no internet service can guarantee perfect security. Sturdy has not completed SOC 2 or GDPR certification. Do not use the service to store secrets or sensitive data that is not necessary for your workflow.</p>

      <h2>7. Your requests and choices</h2>
      <p>You may request access to, correction of, or deletion of personal data, or ask questions about processing, by emailing <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>. We may need to verify your identity and may retain information where required or permitted by law. You can stop using an optional AI feature by not submitting AI requests. To close an account, contact us; canceling a subscription is a separate billing action.</p>

      <h2>8. Children and policy changes</h2>
      <p>Sturdy is a business workflow service and is not designed for children. If you believe a child’s personal data was provided to Sturdy, contact us so we can review the request. We may update this policy when our data practices or applicable requirements change; the effective date above identifies the current version.</p>

      <address className="legal-contact"><strong>Privacy and grievance contact</strong><br />{LEGAL_OPERATOR_NAME}<br />{LEGAL_OPERATOR_ADDRESS}<br /><a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a></address>
    </LegalPage>
  );
}