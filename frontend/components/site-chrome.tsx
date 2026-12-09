import Link from "next/link";

export function Brand() {
  return (
    <Link className="brand-lockup" href="/" aria-label="Sturdy home">
      <span className="brand-symbol" aria-hidden="true"><i /><i /><i /></span>
      <span>sturdy</span>
    </Link>
  );
}

export function SiteHeader() {
  return (
    <header className="site-header content-width">
      <Brand />
      <nav className="site-nav" aria-label="Main navigation">
        <Link href="/#product">Product</Link>
        <Link href="/pricing">Pricing</Link>
        <Link href="/security">Security</Link>
      </nav>
      <div className="site-auth-links">
        <Link href="/login">Sign in</Link>
        <Link className="button button-small" href="/signup">Get started</Link>
      </div>
    </header>
  );
}

export function SiteFooter() {
  return (
    <footer className="site-footer content-width">
      <Brand />
      <p>Automation you can trust with the work that matters.</p>
      <div><Link href="/pricing">Pricing</Link><Link href="/security">Security</Link><Link href="/login">Sign in</Link></div>
      <small>© {new Date().getFullYear()} Sturdy</small>
    </footer>
  );
}