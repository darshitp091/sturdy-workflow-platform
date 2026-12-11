"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { Brand } from "@/components/site-chrome";
import { useAuth } from "@/components/auth-provider";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

const navigation = [
  { href: "/dashboard", label: "Overview", icon: "⌂" },
  { href: "/workflows", label: "Workflows", icon: "◇" },
  { href: "/history", label: "Run history", icon: "↻" },
  { href: "/integrations", label: "Integrations", icon: "⌘" },
  { href: "/support", label: "Support", icon: "?" },
  { href: "/settings", label: "Settings", icon: "⚙" },
];

export function DashboardShell({ children }: { children: React.ReactNode }) {
  const auth = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const isEditor = pathname.startsWith("/workflows/");

  useEffect(() => {
    if (auth.status === "signed-out") {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }
  }, [auth.status, pathname, router]);

  if (auth.status === "loading") return <div className="workspace-state">Opening your workspace…</div>;
  if (auth.status === "unconfigured") {
    return (
      <main className="workspace-state workspace-setup">
        <Brand />
        <h1>Connect your workspace</h1>
        <p>Set the public Supabase URL and anon key in <code>frontend/.env.local</code>, then restart the web app. Never put a service-role key in the browser.</p>
        <Link className="button button-secondary" href="/">Back to Sturdy</Link>
      </main>
    );
  }
  if (auth.status === "signed-out") {
    return <div className="workspace-state">Sending you to sign in…</div>;
  }
  if (auth.status === "error") {
    return <div className="workspace-state"><h1>Could not restore your session</h1><p>{auth.error}</p><Link href="/login">Sign in again</Link></div>;
  }

  async function signOut() {
    const supabase = getSupabaseBrowserClient();
    await supabase?.auth.signOut();
    router.replace("/login");
  }

  const activeLabel = navigation.find((item) => item.href === pathname)?.label ?? (pathname.startsWith("/workflows/") ? "Workflow editor" : "Workspace settings");
  return (
    <div className={`app-frame ${isEditor ? "app-frame-editor" : ""}`}>
      <aside className="app-sidebar">
        <div className="sidebar-brand"><Brand /><span className="workspace-switcher" title="Current workspace">Workspace <span>⌄</span></span></div>
        <nav className="app-navigation" aria-label="Workspace navigation">
          <p className="nav-caption">Workspace</p>
          {navigation.map((item) => (
            <Link className={`nav-link ${pathname === item.href || (item.href === "/workflows" && pathname.startsWith("/workflows/")) ? "nav-link-active" : ""}`} href={item.href} key={item.href}>
              <span className="nav-icon" aria-hidden="true">{item.icon}</span>{item.label}
            </Link>
          ))}
        </nav>
        <div className="sidebar-bottom">
          <span className="avatar-mark">{auth.user?.email?.slice(0, 1).toUpperCase() ?? "S"}</span>
          <span className="user-email" title={auth.user?.email ?? ""}>{auth.user?.email}</span>
          <button type="button" className="icon-button" onClick={signOut} aria-label="Sign out" title="Sign out">↗</button>
        </div>
      </aside>
      <main className="app-main">
        <header className="app-topbar"><div className="breadcrumb"><span>Sturdy</span><span aria-hidden="true">/</span><strong>{activeLabel}</strong></div><div className="topbar-status"><span className="signal-dot" /> Preview environment</div></header>
        <div className="app-content">{children}</div>
      </main>
    </div>
  );
}