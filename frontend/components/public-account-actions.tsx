"use client";

import Link from "next/link";

import { AuthProvider, useAuth } from "@/components/auth-provider";

function AccountLinks({ className, primaryClass }: { className: string; primaryClass: string }) {
  const { status, user } = useAuth();
  if (status === "ready" && user) {
    const initial = user.email?.trim().slice(0, 1).toUpperCase() ?? "U";
    return (
      <div className={`${className} site-auth-signed-in`}>
        <Link className="public-account-link" href="/settings" aria-label={`Account settings for ${user.email ?? "your account"}`}>
          <span className="public-account-avatar" aria-hidden="true">{initial}</span>
          <span className="public-account-email">{user.email ?? "Your account"}</span>
        </Link>
        <Link className={primaryClass} href="/dashboard">Open workspace</Link>
      </div>
    );
  }

  return (
    <div className={className}>
      <Link href="/login">Sign in</Link>
      <Link className={primaryClass} href="/signup">Start building</Link>
    </div>
  );
}

export function PublicAccountActions({ className = "site-auth-links", primaryClass = "button button-small" }: { className?: string; primaryClass?: string }) {
  return <AuthProvider><AccountLinks className={className} primaryClass={primaryClass} /></AuthProvider>;
}