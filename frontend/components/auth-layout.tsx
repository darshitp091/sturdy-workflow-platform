"use client";

import type { ReactNode } from "react";
import Link from "next/link";

import { Brand } from "@/components/site-chrome";
import { ProductCopilot } from "@/components/product-copilot";

export function AuthLayout({ children }: { children: ReactNode }) {
  return (
    <main className="auth-page">
      <div className="auth-backdrop" aria-hidden="true" />
      <header className="auth-top"><Brand /><Link href="/">Back to home</Link></header>
      <div className="auth-layout">
        <aside className="auth-visual" aria-label="A glimpse of the Sturdy workflow workspace">
          <p className="section-label">Built for work that matters</p>
          <h2>Every step has a place. Every run leaves a trace.</h2>
          <p className="auth-visual-copy">Keep triggers, actions, and outcomes together in one readable workflow.</p>
          <div className="auth-mini-flow" aria-hidden="true">
            <div><span className="auth-mini-icon">◷</span><span><b>New event</b><small>Trigger</small></span><i /></div>
            <span className="auth-mini-connector" />
            <div><span className="auth-mini-icon auth-mini-action">✦</span><span><b>Process data</b><small>Action</small></span><i /></div>
            <span className="auth-mini-connector" />
            <div><span className="auth-mini-icon auth-mini-result">✓</span><span><b>Clear result</b><small>Execution trace</small></span><i /></div>
          </div>
          <p className="auth-visual-foot"><span className="auth-status-dot" /> A calmer view of every automation</p>
        </aside>
        <section className="auth-panel">{children}</section>
      </div>
      <ProductCopilot surface="public" />
    </main>
  );
}