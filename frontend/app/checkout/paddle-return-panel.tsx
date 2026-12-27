"use client";

import { initializePaddle } from "@paddle/paddle-js";
import Link from "next/link";
import { useEffect, useState, useSyncExternalStore } from "react";

import { Brand } from "@/components/site-chrome";
import { resolvePaddleDefaultCheckoutConfig } from "@/lib/paddle-default-checkout";

import styles from "./checkout.module.css";

type ReturnStatus = "loading" | "ready" | "completed" | "error" | "missing-transaction" | "unconfigured";

const clientToken = process.env.NEXT_PUBLIC_PADDLE_CLIENT_TOKEN;
const configuredEnvironment = process.env.NEXT_PUBLIC_PADDLE_ENVIRONMENT;

function subscribeToLocation(callback: () => void) {
  window.addEventListener("popstate", callback);
  return () => window.removeEventListener("popstate", callback);
}

function getLocationStatus() {
  return resolvePaddleDefaultCheckoutConfig(
    window.location.search,
    configuredEnvironment,
    clientToken,
  ).status;
}

function getServerStatus() {
  return "loading" as const;
}

const statusCopy: Record<ReturnStatus, { title: string; message: string }> = {
  loading: {
    title: "Opening secure checkout",
    message: "The checkout linked to this page is being prepared.",
  },
  ready: {
    title: "Continue in secure checkout",
    message: "Complete the checkout window to finish your payment or payment-method update.",
  },
  completed: {
    title: "Checkout submitted",
    message: "Sturdy is confirming the billing update. Your account will reflect it after confirmation arrives.",
  },
  error: {
    title: "Checkout could not be opened",
    message: "Please return to Sturdy and try again, or contact support if the issue continues.",
  },
  "missing-transaction": {
    title: "No checkout was found",
    message: "This link does not include a checkout to open. You can review the available plans instead.",
  },
  unconfigured: {
    title: "Checkout is temporarily unavailable",
    message: "The secure checkout is not configured for this environment. Please try again later.",
  },
};

export function PaddleReturnPanel() {
  const configStatus = useSyncExternalStore(subscribeToLocation, getLocationStatus, getServerStatus);
  const [checkoutStatus, setCheckoutStatus] = useState<"loading" | "ready" | "completed" | "error">("loading");
  const status = configStatus === "ready" ? checkoutStatus : configStatus;

  useEffect(() => {
    if (configStatus !== "ready") return;
    const config = resolvePaddleDefaultCheckoutConfig(
      window.location.search,
      configuredEnvironment,
      clientToken,
    );

    if (config.status !== "ready") return;

    let active = true;
    void initializePaddle({
      token: clientToken as string,
      environment: config.environment,
      eventCallback: (event) => {
        if (!active) return;
        if (event.name === "checkout.completed") {
          setCheckoutStatus("completed");
        } else if (event.name === "checkout.error" || event.name === "checkout.payment.error") {
          setCheckoutStatus("error");
        }
      },
    }).then((instance) => {
      if (active) {
        setCheckoutStatus((current) => current === "completed" || current === "error" ? current : instance ? "ready" : "error");
      }
    }).catch(() => {
      if (active) setCheckoutStatus("error");
    });

    return () => { active = false; };
  }, [configStatus]);

  const copy = statusCopy[status];
  const showPlansLink = status === "missing-transaction" || status === "error" || status === "unconfigured";

  return (
    <main className={`marketing-page ${styles.page}`}>
      <section className={styles.card} aria-labelledby="checkout-title">
        <div className={styles.brand}><Brand /></div>
        <p className="section-label">Secure checkout</p>
        <h1 className={styles.title} id="checkout-title">{copy.title}</h1>
        <p className={styles.message} role="status" aria-live="polite">{copy.message}</p>
        {showPlansLink && (
          <div className={styles.actions}>
            <Link className="button button-primary" href="/pricing">View plans</Link>
            <a className="button button-secondary" href="mailto:support@usesturdy.online">Contact support</a>
          </div>
        )}
        <p className={styles.note}>Sturdy updates your subscription after the billing confirmation is received.</p>
      </section>
    </main>
  );
}