import Link from "next/link";

import { ProductCopilot } from "@/components/product-copilot";

export function BrandMark({ className = "" }: { className?: string }) {
  return (
    <span className={`brand-symbol ${className}`.trim()} aria-hidden="true">
      <svg className="brand-glyph" viewBox="0 0 32 32" fill="none">
        <path d="M7 9h5.5a4.5 4.5 0 0 1 4.5 4.5v5a4.5 4.5 0 0 0 4.5 4.5H25" />
        <circle cx="7" cy="9" r="2.2" />
        <circle cx="17" cy="13.5" r="2.2" />
        <circle cx="25" cy="23" r="2.2" />
      </svg>
    </span>
  );
}

export function Brand() {
  return (
    <Link className="brand-lockup" href="/" aria-label="Sturdy home">
      <BrandMark />
      <span>sturdy</span>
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
      </nav>
      <div className="site-auth-links">
        <Link href="/login">Sign in</Link>
        <Link className="button button-small" href="/signup">Start building</Link>
      </div>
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
        <section className="footer-group"><h2>Company</h2><Link href="/security">Security</Link><span>About Sturdy <small>Coming soon</small></span></section>
        <section className="footer-group"><h2>Resources</h2><Link href="/login">Sign in</Link><span>Documentation <small>Coming soon</small></span></section>
        <section className="footer-group"><h2>Legal</h2><Link href="/terms">Terms of Service</Link><Link href="/privacy">Privacy Policy</Link><Link href="/refunds">Refund and Cancellation</Link><Link href="/ai-usage">AI use and copyright</Link></section>
      </div>
    </footer>
  );
}