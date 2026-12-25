"use client";

import { useRouter } from "next/navigation";
import { useState, type FormEvent } from "react";

import { AuthLayout } from "@/components/auth-layout";
import { PasswordField } from "@/components/password-field";
import { SIGNUP_PASSWORD_MIN_LENGTH, validateSignupCredentials } from "@/lib/signup-validation";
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
    const validation = validateSignupCredentials(password, confirmation, true);
    if (!validation.passwordLengthValid) {
      setError(`Use a password with at least ${SIGNUP_PASSWORD_MIN_LENGTH} characters.`);
      return;
    }
    if (!validation.passwordConfirmationValid) {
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

  return <AuthLayout>
    <div className="auth-panel-content" aria-labelledby="password-title">
      <p className="section-label">Account security</p>
      <h1 id="password-title">Choose a new password</h1>
      <p className="auth-subtitle">Use at least {SIGNUP_PASSWORD_MIN_LENGTH} characters. A longer, unique passphrase is recommended.</p>
      <form className="auth-form" onSubmit={updatePassword}>
        <PasswordField id="new-password" label="New password" autoComplete="new-password" value={password} onChange={setPassword} minLength={SIGNUP_PASSWORD_MIN_LENGTH} />
        <PasswordField id="confirm-password" label="Confirm password" autoComplete="new-password" value={confirmation} onChange={setConfirmation} minLength={SIGNUP_PASSWORD_MIN_LENGTH} />
        {error && <p className="form-message" role="alert">{error}</p>}
        <button className="button button-primary auth-submit" type="submit" disabled={busy}>{busy ? "Updating…" : "Update password"}</button>
      </form>
    </div>
  </AuthLayout>;
}