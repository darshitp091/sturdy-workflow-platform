export type PaddleDefaultCheckoutConfig =
  | { status: "ready"; environment: "production" | "sandbox" }
  | { status: "missing-transaction" | "unconfigured" };

export function resolvePaddleDefaultCheckoutConfig(
  search: string,
  configuredEnvironment: string | undefined,
  clientToken: string | undefined,
): PaddleDefaultCheckoutConfig {
  const transactionId = new URLSearchParams(search).get("_ptxn");
  if (!transactionId || !/^txn_[A-Za-z0-9]+$/.test(transactionId)) {
    return { status: "missing-transaction" };
  }

  const isLive = configuredEnvironment === "live";
  const expectedTokenPrefix = isLive ? "live_" : "test_";
  if (!clientToken?.startsWith(expectedTokenPrefix)) {
    return { status: "unconfigured" };
  }

  return { status: "ready", environment: isLive ? "production" : "sandbox" };
}