import Link from "next/link";

import { PublicAccountActions } from "@/components/public-account-actions";
import { ProductCopilot } from "@/components/product-copilot";

export function BrandMark({ className = "" }: { className?: string }) {
  return (
    <span className={`brand-symbol ${className}`.trim()} aria-hidden="true">
      <svg className="brand-glyph" viewBox="0 0 32 32" fill="none">
        <path className="brand-path" d="M7 6h7a6 6 0 0 1 0 12h-1a5.5 5.5 0 0 0 0 11h9" />
        <circle className="brand-node" cx="7" cy="6" r="2.2" />
        <circle className="brand-node" cx="14" cy="18" r="2.2" />
        <circle className="brand-node" cx="22" cy="29" r="2.2" />
      </svg>
    </span>
  );
}

export function Brand() {
  return (
    <Link className="brand-lockup" href="/" aria-label="Sturdy home">
      <BrandMark />
      <span>Sturdy</span>
    </Link>
  );
}

export function SiteHeader() {
  return (
    <header className="site-header content-width">
      <Brand />
      <nav className="site-nav" aria-label="Main navigation">
        <Link href="/product">Product</Link>
        <Link href="/#use-cases">Use cases</Link>
        <Link href="/pricing">Pricing</Link>
        <Link href="/security">Security</Link>
        <Link href="/blog">Blog</Link>
      </nav>
      <PublicAccountActions />
      <ProductCopilot surface="public" />
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="site-footer content-width">
      <div className="footer-brand">
        <Brand />
        <p>Automation you can trust with the work that matters.</p>
        <small>© {new Date().getFullYear()} Sturdy</small>
      </div>
      <div className="footer-columns">
        <section className="footer-group"><h2>Product</h2><Link href="/product">Product overview</Link><Link href="/pricing">Pricing</Link><Link href="/signup">Get started</Link></section>
        <section className="footer-group"><h2>Company</h2><Link href="/about">About Sturdy</Link><Link href="/security">Security</Link></section>
        <section className="footer-group"><h2>Resources</h2><Link href="/product">How Sturdy works</Link><Link href="/blog">Blog</Link><Link href="/login">Sign in</Link></section>
        <section className="footer-group"><h2>Legal</h2><Link href="/terms">Terms of Service</Link><Link href="/privacy">Privacy Policy</Link><Link href="/refunds">Refund and Cancellation</Link><Link href="/ai-usage">AI use and copyright</Link></section>
      </div>
    </footer>
  );
}