"use client";

import { useEffect, useState } from "react";

import { useAuth } from "@/components/auth-provider";
import { apiRequest, type Organization, type Workspace } from "@/lib/api";

export default function SettingsPage() {
  const { accessToken, user } = useAuth();
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [workspace, setWorkspace] = useState<Workspace | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!accessToken) return;
    let active = true;
    Promise.all([apiRequest<Organization[]>("/organizations", accessToken), apiRequest<Workspace[]>("/workspaces", accessToken)])
      .then(([organizations, workspaces]) => {
        if (!active) return;
        setOrganization(organizations[0] ?? null);
        setWorkspace(workspaces[0] ?? null);
      })
      .catch((requestError: unknown) => { if (active) setError(requestError instanceof Error ? requestError.message : "Could not load settings."); });
    return () => { active = false; };
  }, [accessToken]);

  return <div className="page-stack">
    <section className="page-heading-row"><div><p className="section-label">Account and access</p><h1>Settings</h1><p>Organization details and account access.</p></div></section>
    {error && <div className="inline-alert" role="alert">{error}</div>}
    <section className="settings-grid">
      <article className="settings-panel"><h2>Your account</h2><p>Profile details managed through Supabase Auth.</p><div className="settings-value"><span>Email</span><strong>{user?.email ?? "—"}</strong></div><div className="settings-value"><span>Authentication</span><strong>Email and Google sign-in</strong></div></article>
      <article className="settings-panel"><h2>Organization</h2><p>One organization represents a billing account. Member roles are enforced in the database.</p><div className="settings-value"><span>Name</span><strong>{organization?.name ?? "Loading…"}</strong></div><div className="settings-value"><span>Plan</span><strong>{organization?.plan ?? "trial"}</strong></div><div className="settings-value"><span>Workspace</span><strong>{workspace?.name ?? "General"}</strong></div></article>
      <article className="settings-panel"><h2>Security and compliance</h2><p>Row-level security and audit logging are included in the schema. SOC 2 and GDPR work is not represented as certified or complete.</p></article>
      <article className="settings-panel"><h2>Billing</h2><p>Stripe checkout is not enabled yet. You will not be charged in this development preview.</p></article>
    </section>
  </div>;
}