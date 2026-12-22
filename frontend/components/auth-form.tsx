"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import type { FormEvent } from "react";

import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { getSafeNextPath as normalizeSafeNextPath } from "@/lib/safe-next-path";
import { AuthLayout } from "@/components/auth-layout";
import { PasswordField } from "@/components/password-field";

type AuthMode = "login" | "signup" | "reset";

const copy: Record<AuthMode, { title: string; subtitle: string; submit: string }> = {
  login: { title: "Welcome back", subtitle: "Sign in to pick up where your workflows left off.", submit: "Sign in" },
  signup: { title: "Create your workspace", subtitle: "Give your team one place to build and follow its automations.", submit: "Create workspace" },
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
    return normalizeSafeNextPath(next);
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
            emailRedirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(getSafeNextPath())}`,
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
    <AuthLayout>
      <div className="auth-panel-content" aria-labelledby="auth-title">
        <p className="section-label">Your Sturdy workspace</p>
        <h1 id="auth-title">{text.title}</h1>
        <p className="auth-subtitle">{text.subtitle}</p>
        {mode !== "reset" && <button className="button button-provider" type="button" onClick={signInWithGoogle}><svg className="google-mark" viewBox="0 0 48 48" aria-hidden="true"><path fill="#4285F4" d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11a9.4 9.4 0 0 1-4.1 6.2v5.1h6.6c3.9-3.6 6.1-8.8 6.1-15Z" /><path fill="#34A853" d="M24 44c5.5 0 10.1-1.8 13.5-4.9l-6.6-5.1c-1.8 1.2-4.1 2-6.9 2-5.3 0-9.8-3.6-11.4-8.4H5.8v5.3A20.4 20.4 0 0 0 24 44Z" /><path fill="#FBBC05" d="M12.6 27.6a12.3 12.3 0 0 1 0-7.2v-5.3H5.8a20.3 20.3 0 0 0 0 17.8l6.8-5.3Z" /><path fill="#EA4335" d="M24 12c3 0 5.7 1 7.8 3.1l5.8-5.8C34.1 6.1 29.5 4 24 4A20.4 20.4 0 0 0 5.8 15.1l6.8 5.3C14.2 15.6 18.7 12 24 12Z" /></svg>Continue with Google</button>}
        {mode !== "reset" && <div className="auth-divider"><span>or use email</span></div>}
        <form className="auth-form" onSubmit={submit}>
          {mode === "signup" && (
            <>
              <label>Full name<input autoComplete="name" value={fullName} onChange={(event) => setFullName(event.target.value)} required /></label>
              <label>Workspace name<input autoComplete="organization" value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} required /><span className="field-hint">This becomes your team’s URL — you can change it later.</span></label>
            </>
          )}
          <label>Email address<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
          {mode !== "reset" && <PasswordField id="auth-password" label="Password" autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={setPassword} />}
          {mode === "login" && <Link className="form-aux-link" href="/reset-password">Forgot password?</Link>}
          {message && <p className="form-message" role="alert">{message}</p>}
          {success && <p className="form-success" role="status">{success}</p>}
          <button className="button button-primary auth-submit" type="submit" disabled={busy}>{busy ? "Please wait…" : text.submit}</button>
        </form>
        <p className="auth-switch">
          {mode === "login" ? <>New to Sturdy? <Link href="/signup" onClick={(event) => { event.preventDefault(); router.push(`/signup?next=${encodeURIComponent(getSafeNextPath())}`); }}>Create a workspace</Link></> : mode === "signup" ? <>Already have a workspace? <Link href="/login" onClick={(event) => { event.preventDefault(); router.push(`/login?next=${encodeURIComponent(getSafeNextPath())}`); }}>Sign in</Link></> : <>Remembered it? <Link href="/login">Back to sign in</Link></>}
        </p>
        <p className="auth-trial">10-day trial · No payment card required</p>
      </div>
    </AuthLayout>
  );
}