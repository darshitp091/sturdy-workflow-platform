import { LegalPage } from "@/components/legal-page";
import { LEGAL_OPERATOR_ADDRESS, LEGAL_OPERATOR_NAME, POLICY_EFFECTIVE_DATE, SUPPORT_EMAIL } from "@/lib/legal-info";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "Refund and Cancellation Policy",
  "Learn how to cancel a Sturdy subscription, what happens to access, when a refund request may be submitted, and how to contact support.",
  "/refunds",
);

export default function RefundsPage() {
  return (
    <LegalPage title="Refund and Cancellation Policy" summary="You can cancel at any time. This policy explains when cancellation prevents a trial charge, when an eligible refund request is submitted, and what happens while it is reviewed.">
      <p><strong>Effective date: {POLICY_EFFECTIVE_DATE}.</strong> Sturdy is operated by {LEGAL_OPERATOR_NAME}, an individual and not a registered company, at {LEGAL_OPERATOR_ADDRESS}. Billing and refund questions: <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>.</p>

      <h2>Seven-day trial</h2>
      <p>Standard and Pro may each include one free seven-day trial per Sturdy organization. A payment method is required before the trial starts. Checkout shows the plan, currency, recurring price, applicable tax, trial length, and renewal terms before confirmation. You are not charged the subscription price during the free trial.</p>
      <p>Cancel before the trial end time shown at checkout to prevent the first subscription charge. If you do not cancel before that time, your payment provider automatically charges the payment method for the recurring amount shown at checkout and continues the subscription on its displayed renewal schedule. A workspace that has already used its trial can rejoin on a paid plan without receiving a second free trial.</p>

      <h2>Cancel a paid subscription</h2>
      <p>You may request cancellation at any time. Use self-service controls in Sturdy Billing if they are available in your workspace; otherwise, email us to request cancellation. Once processed, cancellation stops the next renewal; unless a refund is approved, access remains available through the paid period already covered. Canceling a subscription does not, by itself, refund a completed charge.</p>

      <h2>Voluntary refund requests</h2>
      <p>If you cancel within 48 hours of any successful subscription charge, including a renewal, Sturdy automatically submits a full refund request for that charge to the payment provider. This is a request, not a guarantee of approval. The provider may review, approve, or reject a refund; its decision and processing time control the result. If approved, the provider returns the amount to the original payment method, subject to its processing times.</p>
      <p>When the provider confirms approval, Sturdy pauses paid access for the refunded subscription. If the provider rejects the request, cancellation still stops the next renewal and access continues through the paid period. If you cancel more than 48 hours after a successful charge, the cancellation still prevents a later renewal, but the charge is not eligible for this voluntary refund request.</p>
      <p>This voluntary policy does not limit any refund, cancellation, or other consumer right that applicable law requires. If you believe a charge was unauthorized or a legal right applies, contact us promptly and include your transaction reference if available. Never email a full card number, security code, password, or API key.</p>

      <h2>How to contact us</h2>
      <p>Use the Billing section of your authenticated Sturdy workspace to request cancellation when self-service controls are available. If they are not available in your workspace, or for a refund, charge, or cancellation-status question, email <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a> with “Billing” in the subject and include the account email and transaction reference, if available. We aim to acknowledge consumer grievances within 48 hours and resolve them within one month, subject to applicable requirements.</p>
      <address className="legal-contact"><strong>Operator and grievance contact</strong><br />{LEGAL_OPERATOR_NAME}<br />{LEGAL_OPERATOR_ADDRESS}<br /><a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a></address>
    </LegalPage>
  );
}