import assert from "node:assert/strict";
import test from "node:test";

import { buildSignupPlanHref, calculateAnnualPricing } from "../lib/pricing.ts";

test("calculates 20% annual savings from the twelve monthly payments", () => {
  assert.deepEqual(calculateAnnualPricing(4900), {
    annualTotalCents: 47040,
    equivalentMonthlyCents: 3920,
    savingsCents: 11760,
  });
  assert.deepEqual(calculateAnnualPricing(12900), {
    annualTotalCents: 123840,
    equivalentMonthlyCents: 10320,
    savingsCents: 30960,
  });
});

test("carries selected plan and billing interval into signup", () => {
  assert.equal(buildSignupPlanHref("standard", "monthly"), "/signup?plan=standard&billing_interval=monthly");
  assert.equal(buildSignupPlanHref("pro", "yearly"), "/signup?plan=pro&billing_interval=yearly");
});