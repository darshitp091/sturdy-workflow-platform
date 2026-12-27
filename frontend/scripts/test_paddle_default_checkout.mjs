import assert from "node:assert/strict";
import test from "node:test";

import { resolvePaddleDefaultCheckoutConfig } from "../lib/paddle-default-checkout.ts";

test("accepts a valid Live transaction link with a Live client token", () => {
  assert.deepEqual(
    resolvePaddleDefaultCheckoutConfig("?_ptxn=txn_01abc123", "live", "live_publictoken"),
    { status: "ready", environment: "production" },
  );
});

test("accepts a valid Sandbox transaction link with a test token", () => {
  assert.deepEqual(
    resolvePaddleDefaultCheckoutConfig("?_ptxn=txn_01abc123", "sandbox", "test_publictoken"),
    { status: "ready", environment: "sandbox" },
  );
});

test("does not initialize without a valid Paddle transaction query", () => {
  assert.deepEqual(
    resolvePaddleDefaultCheckoutConfig("?txn=txn_01abc123", "live", "live_publictoken"),
    { status: "missing-transaction" },
  );
  assert.deepEqual(
    resolvePaddleDefaultCheckoutConfig("?_ptxn=not-a-transaction", "live", "live_publictoken"),
    { status: "missing-transaction" },
  );
});

test("rejects missing or environment-mismatched client tokens", () => {
  assert.deepEqual(
    resolvePaddleDefaultCheckoutConfig("?_ptxn=txn_01abc123", "live", undefined),
    { status: "unconfigured" },
  );
  assert.deepEqual(
    resolvePaddleDefaultCheckoutConfig("?_ptxn=txn_01abc123", "live", "test_publictoken"),
    { status: "unconfigured" },
  );
});