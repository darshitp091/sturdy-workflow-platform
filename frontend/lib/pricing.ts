export type BillingInterval = "monthly" | "yearly";
export type PricingPlan = "standard" | "pro";

export function calculateAnnualPricing(monthlyPriceCents: number) {
  if (!Number.isSafeInteger(monthlyPriceCents) || monthlyPriceCents <= 0) {
    throw new RangeError("Monthly price must be a positive whole number of cents.");
  }

  const annualTotalCents = Math.round(monthlyPriceCents * 12 * 0.8);
  return {
    annualTotalCents,
    equivalentMonthlyCents: Math.round(annualTotalCents / 12),
    savingsCents: monthlyPriceCents * 12 - annualTotalCents,
  };
}

export function buildSignupPlanHref(plan: PricingPlan, billingInterval: BillingInterval) {
  const params = new URLSearchParams({ plan, billing_interval: billingInterval });
  return `/signup?${params.toString()}`;
}

export function formatUsdCents(amountInCents: number) {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(amountInCents / 100);
}