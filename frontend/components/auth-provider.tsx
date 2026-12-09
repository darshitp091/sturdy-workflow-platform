"use client";

import { createContext, useContext, useEffect, useState } from "react";
import type { Session, User } from "@supabase/supabase-js";

import { getSupabaseBrowserClient } from "@/lib/supabase/client";

type AuthState = {
  status: "loading" | "ready" | "signed-out" | "unconfigured" | "error";
  accessToken: string | null;
  user: User | null;
  error: string | null;
};

const AuthContext = createContext<AuthState>({
  status: "loading",
  accessToken: null,
  user: null,
  error: null,
});

export function useAuth() {
  return useContext(AuthContext);
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const configured = Boolean(process.env.NEXT_PUBLIC_SUPABASE_URL && process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY);
  const [state, setState] = useState<AuthState>({
    status: configured ? "loading" : "unconfigured",
    accessToken: null,
    user: null,
    error: null,
  });

  useEffect(() => {
    if (!configured) return;
    const supabase = getSupabaseBrowserClient();
    if (!supabase) return;

    let active = true;
    const applySession = (session: Session | null) => {
      if (!active) return;
      setState(session
        ? { status: "ready", accessToken: session.access_token, user: session.user, error: null }
        : { status: "signed-out", accessToken: null, user: null, error: null });
    };

    const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, session) => applySession(session));
    void supabase.auth.getSession().then(({ data, error }) => {
      if (!active) return;
      if (error) {
        setState({ status: "error", accessToken: null, user: null, error: error.message });
      } else {
        applySession(data.session);
      }
    });

    return () => {
      active = false;
      subscription.unsubscribe();
    };
  }, [configured]);

  return <AuthContext.Provider value={state}>{children}</AuthContext.Provider>;
}