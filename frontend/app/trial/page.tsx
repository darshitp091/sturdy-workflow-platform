import type { Metadata } from "next";

import { AuthProvider } from "@/components/auth-provider";
import { TrialSelection } from "@/components/trial-selection";

export const metadata: Metadata = {
  title: "Choose your plan",
  description: "Choose Standard or Pro and review trial and billing terms.",
  robots: { index: false, follow: false },
};

export default async function TrialPage({ searchParams }: { searchParams: Promise<{ plan?: string; billing_interval?: string }> }) {
  const params = await searchParams;
  const initialPlan = params.plan === "pro" ? "pro" : "standard";
  const initialBillingInterval = params.billing_interval === "yearly" ? "yearly" : "monthly";
  return <AuthProvider><TrialSelection initialPlan={initialPlan} initialBillingInterval={initialBillingInterval} /></AuthProvider>;
}