"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect } from "react";

import { Brand } from "@/components/site-chrome";
import { useAuth } from "@/components/auth-provider";
import { ProductCopilot } from "@/components/product-copilot";
import { WorkspaceTopbar } from "@/components/workspace-topbar";
import { apiRequest } from "@/lib/api";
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
  const isEditor = pathname.startsWith("/workflows/") && pathname.split("/").filter(Boolean).length === 2;

  useEffect(() => {
    if (auth.status !== "signed-out") return;
    const redirectTimer = window.setTimeout(() => {
      router.replace(`/login?next=${encodeURIComponent(pathname)}`);
    }, 120);
    return () => window.clearTimeout(redirectTimer);
  }, [auth.status, pathname, router]);

  useEffect(() => {
    if (auth.status !== "ready" || !auth.accessToken) return;
    void apiRequest("/organizations/invitations/accept", auth.accessToken, { method: "POST" }).catch(() => undefined);
  }, [auth.accessToken, auth.status]);

  if (auth.status === "loading") return <div className="workspace-state">Opening your workspace…</div>;
  if (auth.status === "unconfigured") {
    return (
      <main className="workspace-state workspace-setup">
        <Brand />
        <h1>Connect your workspace</h1>
        <p>Your workspace connection is not ready yet. Refresh the page or contact support if the problem continues.</p>
        <Link className="button button-secondary" href="/">Back to Sturdy</Link>
      </main>
    );
  }
  if (auth.status === "signed-out") {
    return <div className="workspace-state">Sending you to sign in…</div>;
  }
  if (auth.status === "error") {
    return <div className="workspace-state"><h1>We couldn’t restore your session</h1><p>Sign in again to continue to your workspace.</p><Link href="/login">Sign in again</Link></div>;
  }

  async function signOut() {
    const supabase = getSupabaseBrowserClient();
    await supabase?.auth.signOut();
    router.replace("/login");
  }

  const activeLabel = navigation.find((item) => item.href === pathname)?.label
    ?? (pathname.startsWith("/workflows/")
      ? pathname.includes("/runs/") ? "Run details" : "Workflow editor"
      : "Workspace settings");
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
        <WorkspaceTopbar activeLabel={activeLabel} accessToken={auth.accessToken} email={auth.user?.email ?? ""} onSignOut={signOut} />
        <div className="app-content">{children}</div>
      </main>
      <ProductCopilot surface="workspace" />
    </div>
  );
}