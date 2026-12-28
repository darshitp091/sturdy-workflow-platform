"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import type { FormEvent } from "react";

import { getSupabaseBrowserClient } from "@/lib/supabase/client";
import { getSafeNextPath as normalizeSafeNextPath } from "@/lib/safe-next-path";
import { AuthLayout } from "@/components/auth-layout";
import { PasswordField } from "@/components/password-field";
import { POLICY_VERSION } from "@/lib/legal-info";
import { SIGNUP_PASSWORD_MIN_LENGTH, validateSignupCredentials } from "@/lib/signup-validation";

type AuthMode = "login" | "signup" | "reset";

const copy: Record<AuthMode, { title: string; subtitle: string; submit: string }> = {
  login: { title: "Welcome back", subtitle: "Sign in to pick up where your workflows left off.", submit: "Sign in" },
  signup: { title: "Create your workspace", subtitle: "Verify your email, choose a plan, then start your seven-day trial.", submit: "Create account" },
  reset: { title: "Reset your password", subtitle: "We’ll send a secure reset link to your inbox.", submit: "Send reset link" },
};

export function AuthForm({ mode, initialMessage = "" }: { mode: AuthMode; initialMessage?: string }) {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [passwordConfirmation, setPasswordConfirmation] = useState("");
  const [acceptedPolicies, setAcceptedPolicies] = useState(false);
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

  function getSignupNextPath(includeConsentMarker = false) {
    const searchParams = new URLSearchParams(window.location.search);
    const requestedPlan = searchParams.get("plan");
    const plan = requestedPlan === "pro" ? "pro" : requestedPlan === "standard" ? "standard" : "";
    const billingInterval = searchParams.get("billing_interval") === "yearly" ? "yearly" : "monthly";
    const params = new URLSearchParams();
    if (plan) params.set("plan", plan);
    params.set("billing_interval", billingInterval);
    if (includeConsentMarker) params.set("policy_version", POLICY_VERSION);
    const query = params.toString();
    return `/trial${query ? `?${query}` : ""}`;
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage("");
    setSuccess("");
    if (!supabase) {
      setMessage("Authentication is not configured. Add the Supabase URL and public anon key to frontend/.env.local.");
      return;
    }
    if (mode === "signup") {
      const validation = validateSignupCredentials(password, passwordConfirmation, acceptedPolicies);
      if (!validation.passwordLengthValid) {
        setMessage(`Use a password with at least ${SIGNUP_PASSWORD_MIN_LENGTH} characters.`);
        return;
      }
      if (!validation.passwordConfirmationValid) {
        setMessage("The password and confirmation do not match.");
        return;
      }
      if (!validation.acceptedPolicies) {
        setMessage("Accept the Terms of Service and Privacy Policy to create an account.");
        return;
      }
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
            data: {
              full_name: fullName,
              organization_name: organizationName,
              terms_privacy_policy_version: POLICY_VERSION,
              terms_privacy_accepted_at: new Date().toISOString(),
            },
            emailRedirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(getSignupNextPath(true))}`,
          },
        });
        if (error) throw error;
        if (data.session) {
          router.replace(getSignupNextPath());
          router.refresh();
        } else {
          setSuccess("Check your email to verify your account. After verification, choose Standard or Pro and review the trial and billing terms.");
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
    if (mode === "signup" && !acceptedPolicies) {
      setMessage("Accept the Terms of Service and Privacy Policy before continuing.");
      return;
    }
    const { error } = await supabase.auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: `${window.location.origin}/auth/callback?next=${encodeURIComponent(mode === "signup" ? getSignupNextPath(true) : getSafeNextPath())}`,
      },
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
        {mode === "signup" && <label className="signup-consent"><input type="checkbox" checked={acceptedPolicies} onChange={(event) => setAcceptedPolicies(event.target.checked)} /><span>I agree to the <Link href="/terms" target="_blank">Terms of Service</Link> and <Link href="/privacy" target="_blank">Privacy Policy</Link>.</span></label>}
        {mode !== "reset" && <button className="button button-provider" type="button" onClick={signInWithGoogle} disabled={mode === "signup" && !acceptedPolicies}><svg className="google-mark" viewBox="0 0 48 48" aria-hidden="true"><path fill="#4285F4" d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11a9.4 9.4 0 0 1-4.1 6.2v5.1h6.6c3.9-3.6 6.1-8.8 6.1-15Z" /><path fill="#34A853" d="M24 44c5.5 0 10.1-1.8 13.5-4.9l-6.6-5.1c-1.8 1.2-4.1 2-6.9 2-5.3 0-9.8-3.6-11.4-8.4H5.8v5.3A20.4 20.4 0 0 0 24 44Z" /><path fill="#FBBC05" d="M12.6 27.6a12.3 12.3 0 0 1 0-7.2v-5.3H5.8a20.3 20.3 0 0 0 0 17.8l6.8-5.3Z" /><path fill="#EA4335" d="M24 12c3 0 5.7 1 7.8 3.1l5.8-5.8C34.1 6.1 29.5 4 24 4A20.4 20.4 0 0 0 5.8 15.1l6.8 5.3C14.2 15.6 18.7 12 24 12Z" /></svg>Continue with Google</button>}
        {mode !== "reset" && <div className="auth-divider"><span>or use email</span></div>}
        <form className="auth-form" onSubmit={submit}>
          {mode === "signup" && (
            <>
              <label>Full name<input autoComplete="name" value={fullName} onChange={(event) => setFullName(event.target.value)} required /></label>
              <label>Workspace name<input autoComplete="organization" value={organizationName} onChange={(event) => setOrganizationName(event.target.value)} required /><span className="field-hint">This becomes your team’s URL — you can change it later.</span></label>
            </>
          )}
          <label>Email address<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
          {mode !== "reset" && <PasswordField id="auth-password" label="Password" autoComplete={mode === "login" ? "current-password" : "new-password"} value={password} onChange={setPassword} minLength={mode === "signup" ? SIGNUP_PASSWORD_MIN_LENGTH : undefined} />}
          {mode === "signup" && <>
            <p className="password-requirements">Use at least {SIGNUP_PASSWORD_MIN_LENGTH} characters. A longer, unique passphrase is recommended.</p>
            <PasswordField id="auth-password-confirm" label="Confirm password" autoComplete="new-password" value={passwordConfirmation} onChange={setPasswordConfirmation} minLength={SIGNUP_PASSWORD_MIN_LENGTH} />
          </>}
          {mode === "login" && <Link className="form-aux-link" href="/reset-password">Forgot password?</Link>}
          {message && <p className="form-message" role="alert">{message}</p>}
          {success && <p className="form-success" role="status">{success}</p>}
          <button className="button button-primary auth-submit" type="submit" disabled={busy || (mode === "signup" && !acceptedPolicies)}>{busy ? "Please wait…" : text.submit}</button>
        </form>
        <p className="auth-switch">
          {mode === "login" ? <>New to Sturdy? <Link href="/signup" onClick={(event) => { event.preventDefault(); router.push(`/signup?next=${encodeURIComponent(getSafeNextPath())}`); }}>Create a workspace</Link></> : mode === "signup" ? <>Already have a workspace? <Link href="/login" onClick={(event) => { event.preventDefault(); router.push(`/login?next=${encodeURIComponent(getSafeNextPath())}`); }}>Sign in</Link></> : <>Remembered it? <Link href="/login">Back to sign in</Link></>}
        </p>
        {mode === "signup" && <p className="auth-trial">7-day free trial · Payment method required · Cancel before the trial ends to avoid the first charge.</p>}
      </div>
    </AuthLayout>
  );
}