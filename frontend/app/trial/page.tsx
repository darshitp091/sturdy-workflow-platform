import type { Metadata } from "next";

import { AuthProvider } from "@/components/auth-provider";
import { TrialSelection } from "@/components/trial-selection";

export const metadata: Metadata = {
  title: "Choose your plan",
  description: "Choose Standard or Pro and review Paddle trial and billing terms.",
};

export default async function TrialPage({ searchParams }: { searchParams: Promise<{ plan?: string }> }) {
  const params = await searchParams;
  const initialPlan = params.plan === "pro" ? "pro" : "standard";
  return <AuthProvider><TrialSelection initialPlan={initialPlan} /></AuthProvider>;
}