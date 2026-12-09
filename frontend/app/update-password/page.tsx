"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { Brand } from "@/components/site-chrome";
import { getSupabaseBrowserClient } from "@/lib/supabase/client";

export default function UpdatePasswordPage() {
  const router = useRouter();
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function updatePassword(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    if (password !== confirmation) {
      setError("The passwords do not match.");
      return;
    }
    const supabase = getSupabaseBrowserClient();
    if (!supabase) {
      setError("Authentication is not configured. Add the Supabase URL and public anon key to frontend/.env.local.");
      return;
    }

    setBusy(true);
    const { error: updateError } = await supabase.auth.updateUser({ password });
    setBusy(false);
    if (updateError) {
      setError(updateError.message);
      return;
    }
    router.replace("/dashboard");
    router.refresh();
  }

  return <main className="auth-page">
    <div className="auth-top"><Brand /><Link href="/">Back to home</Link></div>
    <section className="auth-panel" aria-labelledby="password-title">
      <p className="section-label">Account security</p>
      <h1 id="password-title">Choose a new password</h1>
      <p className="auth-subtitle">Use at least 10 characters you haven’t used before.</p>
      <form className="auth-form" onSubmit={updatePassword}>
        <label>New password<input type="password" autoComplete="new-password" minLength={10} value={password} onChange={(event) => setPassword(event.target.value)} required /></label>
        <label>Confirm password<input type="password" autoComplete="new-password" minLength={10} value={confirmation} onChange={(event) => setConfirmation(event.target.value)} required /></label>
        {error && <p className="form-message" role="alert">{error}</p>}
        <button className="button button-primary auth-submit" type="submit" disabled={busy}>{busy ? "Updating…" : "Update password"}</button>
      </form>
    </section>
  </main>;
}