"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import type { FormEvent } from "react";

import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { Brand } from "@/components/site-chrome";

type AuthMode = "login" | "signup" | "reset";

const copy: Record<AuthMode, { title: string; subtitle: string; submit: string }> = {
  login: { title: "Welcome back", subtitle: "Sign in to pick up where your workflows left off.", submit: "Sign in" },
  signup: { title: "Make room for reliable", subtitle: "Create a workspace for the automations your team depends on.", submit: "Create workspace" },
  reset: { title: "Reset your password", subtitle: "We’ll send a secure reset link to your inbox.", submit: "Send reset link" },
};

export function AuthForm({ mode, initialMessage = "" }: { mode: AuthMode; initialMessage?: string }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [organizationName, setOrganizationName] = useState("");
  const [message, setMessage] = useState(initialMessage);
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const supabase = getSupabaseBrowserClient();


  function getSafeNextPath() {
    const next = new URLSearchParams(window.location.search).get("next");
    return next?.startsWith("/") && !next.startsWith("//") ? next : "/dashboard";
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    setSuccess("");
    if (!supabase) {
      setMessage("Authentication is not configured. Add the Supabase URL and public anon key to frontend/.env.local.");
      return;
    }

    setBusy(true);
    try {
      if (mode === "login") {
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        if (error) throw error;
        router.replace(getSafeNextPath());
        router.refresh();
      } else if (mode === "signup") {
        const { data, error } = await supabase.auth.signUp({
          email,
          password,
          options: {
            data: { full_name: fullName, organization_name: organizationName },
            emailRedirectTo: `${window.location.origin}/auth/callback?next=/dashboard`,
          },
        });
        if (error) throw error;
        if (data.session) {
          router.replace(getSafeNextPath());
          router.refresh();
        } else {
          setSuccess("Check your email to confirm your account, then sign in to open your workspace.");
        }
      } else {
        const { error } = await supabase.auth.resetPasswordForEmail(email, {
          redirectTo: `${window.location.origin}/auth/callback?next=/update-password`,
        });
        if (error) throw error;
        setSuccess("If an account exists for that address, a password reset link is on its way.");
      }
    } catch (error) {
      setMessage(error instanceof Error ? error.message : "The request could not be completed.");
    } finally {
      setBusy(false);
    }
  }

  async function signInWithGoogle() {
    if (!supabase) {
      setMessage("Authentication is not configured. Add the Supabase URL and public anon key to frontend/.env.local.");
      return;
    }
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: { redirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(getSafeNextPath())}` },
    });
    if (error) setMessage(error.message);
  }

  const text = copy[mode];
  return (
    <main className="auth-page">
      <div className="auth-backdrop" aria-hidden="true"><span /><span /><span /></div>
      <div className="auth-top"><Brand /><Link href="/">Back to home</Link></div>
      <section className="auth-panel" aria-labelledby="auth-title">
        <p className="section-label">Your Sturdy workspace</p>
        <h1 id="auth-title">{text.title}</h1>
        <p className="auth-subtitle">{text.subtitle}</p>
        {mode !== "reset" && <button className="button button-provider" type="button" onClick={signInWithGoogle}>Continue with Google</button>}
        {mode !== "reset" && <div className="auth-divider"><span>or use email</span></div>}
        <form className="auth-form" onSubmit={submit}>
          {mode === "signup" && (
            <>
              <label>Full name<input autoComplete="name" value={fullName} onChange={(event) => setFullName(event.target.value)} required /></label>
              <label>Workspace name<input autoComplete="organization" value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} required /></label>
            </>
          )}
          <label>Email address<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
          {mode !== "reset" && <label>Password<input type="password" autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={10} value={password} onChange={(event) => setPassword(event.target.value)} required /></label>}
          {mode === "login" && <Link className="form-aux-link" href="/reset-password">Forgot password?</Link>}
          {message && <p className="form-message" role="alert">{message}</p>}
          {success && <p className="form-success" role="status">{success}</p>}
          <button className="button button-primary auth-submit" type="submit" disabled={busy}>{busy ? "Please wait…" : text.submit}</button>
        </form>
        <p className="auth-switch">
          {mode === "login" ? <>New to Sturdy? <Link href="/signup">Create a workspace</Link></> : mode === "signup" ? <>Already have a workspace? <Link href="/login">Sign in</Link></> : <>Remembered it? <Link href="/login">Back to sign in</Link></>}
        </p>
        <p className="auth-trial">10-day trial · No payment card required</p>
      </section>
    </main>
  );
}