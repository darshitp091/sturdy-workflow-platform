import Link from "next/link";

import { LegalPage } from "@/components/legal-page";
import { LEGAL_OPERATOR_ADDRESS, LEGAL_OPERATOR_NAME, SUPPORT_EMAIL } from "@/lib/legal-info";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "Terms of Service",
  "Terms for Sturdy accounts, workflow use, plans, seven-day trials, recurring billing, cancellation, refunds, and customer rights.",
  "/terms",
);

export default function TermsPage() {
  return (
    <LegalPage title="Terms of Service" summary="These terms explain the Sturdy service, account responsibilities, paid plans, trial conversion, cancellation, and your rights.">
      <p>These Terms of Service (“Terms”) apply when you access or use Sturdy at usesturdy.online and its related applications. Sturdy is operated by {LEGAL_OPERATOR_NAME}, an individual and not a registered company, at {LEGAL_OPERATOR_ADDRESS}. The service is currently intended for customers in India. Contact: <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>.</p>

      <h2>1. The service and these terms</h2>
      <p>Sturdy provides a workflow automation workspace for creating, reviewing, and managing workflows, integrations, execution history, and related support features. Features may be marked preview, limited, or unavailable; a catalog listing does not mean every integration or workflow capability is currently executable. We may change or discontinue features, but we will not remove rights that applicable law does not allow us to limit.</p>
      <p>By creating an account and checking the agreement box, you agree to these Terms and the <Link href="/privacy">Privacy Policy</Link>. If you do not agree, do not create or use an account.</p>

      <h2>2. Accounts and workspace use</h2>
      <p>Provide accurate account information, protect your login credentials, and promptly notify us if you suspect unauthorized access. You are responsible for activity under your account and for deciding which people may access your workspace. Workspace owners and admins can grant access to teammates.</p>
      <p>Use Sturdy only for lawful purposes. Do not misuse the service, interfere with its security, attempt unauthorized access, upload malicious content, or use it to violate another person’s rights or the terms of a connected provider.</p>

      <h2>3. Workflows, integrations, and external effects</h2>
      <p>You are responsible for the workflows you design, the data and destinations you select, the permissions you grant to connected services, and reviewing a workflow before enabling or running it. A workflow may send messages, change records, or otherwise affect third-party services when you configure and execute it. Sturdy does not promise that a workflow is suitable, error-free, or compatible with every provider or account.</p>
      <p>Integration connections may be facilitated by Nango or the relevant provider. Third-party services are governed by their own terms and privacy practices. You authorize Sturdy to process the information needed to provide the connections and actions you request.</p>

      <h2>4. Your content and AI-assisted features</h2>
      <p>You keep your rights to content you submit. You give Sturdy permission to host, reproduce, transmit, and process that content as needed to provide, secure, support, and improve the service. This permission ends when the content is deleted, except where retention is needed for backups, security, disputes, or legal obligations.</p>
      <p>When you use AI-assisted workflow drafting, the prompt and limited context needed to produce a draft are sent to the AI provider configured for Sturdy. Staff-authorized support AI may process selected support-ticket text. Do not include passwords, API keys, payment details, confidential information, or sensitive personal data in prompts or support messages. AI output may be inaccurate or incomplete; review it yourself. A workflow draft is not saved or executed by the AI feature unless you separately take those actions in the product. Read the <Link href="/ai-usage">AI use notice</Link>.</p>

      <h2>5. Seven-day trial and recurring billing</h2>
      <p>Standard and Pro may each be offered with one free seven-day trial per Sturdy organization. A payment method is required before the trial begins. Checkout displays the selected plan, currency, recurring amount, tax where applicable, trial duration, and renewal terms before you confirm. The payment provider stores your payment method; Sturdy does not receive or store your full card number or security code.</p>
      <p>The seven-day period begins when the payment provider confirms the trial subscription. No subscription price is due during the free trial. Unless you cancel before the trial ends, the payment provider automatically charges the payment method for the recurring price shown at checkout and renews the subscription on the billing schedule shown there. If a workspace has already used its trial, a later subscription starts without another free trial. Changing Standard/Pro during an active trial changes the plan that will apply at conversion; the confirmation screen must show the resulting recurring amount before you confirm.</p>
      <p>Taxes, billing currency, payment methods, invoices, and payment processing are presented at checkout. Do not rely on planning estimates or old website screenshots; the checkout summary is the final price disclosure for the transaction.</p>

      <h2>6. Cancellation and refunds</h2>
      <p>You may cancel a trial at any time before its stated end to prevent the first subscription charge. After a trial converts or a paid subscription renews, you may cancel at any time to stop the next renewal; unless the payment provider confirms a refund, access continues through the paid period already covered.</p>
      <p>If you cancel within 48 hours of a successful subscription charge, including a renewal charge, Sturdy automatically submits a request to the payment provider for a full refund of that charge. The provider may review, approve, or reject the request; approval and processing time are not guaranteed. If the provider approves the refund, Sturdy pauses access for the refunded subscription. If the provider rejects it, your cancellation still stops the next renewal and access continues through the paid period. Cancellation after 48 hours stops future renewal but does not qualify for this voluntary refund request. These terms do not limit any refund or cancellation right that applicable law requires.</p>

      <h2>7. Availability, suspension, and termination</h2>
      <p>We work to keep Sturdy available, but we do not promise uninterrupted operation. We may restrict or suspend access to protect users, investigate suspected misuse, comply with law, or address non-payment. You may stop using Sturdy and request account closure by contacting us. Account closure does not automatically erase records that must be retained for billing, security, backups, or legal reasons.</p>

      <h2>8. Disclaimers and liability</h2>
      <p>To the extent permitted by law, Sturdy is provided on an “as available” basis and we do not warrant that it will be uninterrupted, error-free, or suitable for a particular purpose. Nothing in these Terms excludes consumer protections or other rights that cannot lawfully be excluded. To the extent a limitation is permitted, neither party is liable for losses that are indirect or consequential and not reasonably foreseeable; this does not limit liability that applicable law does not allow us to limit.</p>

      <h2>9. Changes and contact</h2>
      <p>We may update these Terms as the service or law changes. We will post the revised version here and update its effective date. If a change materially affects your rights, we will provide notice through the service or by email where practicable. Continued use after the effective date is subject to the revised Terms, without affecting rights that require separate consent.</p>
      <address className="legal-contact"><strong>Operator and grievance contact</strong><br />{LEGAL_OPERATOR_NAME}<br />{LEGAL_OPERATOR_ADDRESS}<br /><a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a></address>
      <p>For a consumer grievance, email the address above with “Consumer grievance” in the subject and enough detail to identify the issue. We aim to acknowledge grievances within 48 hours and resolve them within one month, subject to applicable requirements.</p>
    </LegalPage>
  );
}