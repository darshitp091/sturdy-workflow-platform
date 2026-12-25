import { NextResponse, type NextRequest } from "next/server";

import { getSupabaseServerClient } from "@/lib/supabase/server";
import { getSafeNextPath } from "@/lib/safe-next-path";
import { POLICY_VERSION } from "@/lib/legal-info";

export async function GET(request: NextRequest) {
  const code = request.nextUrl.searchParams.get("code");
  const nextPath = getSafeNextPath(request.nextUrl.searchParams.get("next"));
  const supabase = await getSupabaseServerClient();

  if (!supabase || !code) {
    return NextResponse.redirect(new URL("/login?error=Could+not+complete+sign+in", request.url));
  }

  const { error } = await supabase.auth.exchangeCodeForSession(code);
  if (error) {
    return NextResponse.redirect(new URL("/login?error=Sign+in+link+expired", request.url));
  }

  const destination = new URL(nextPath, request.url);
  if (destination.pathname === "/trial" && destination.searchParams.get("policy_version") === POLICY_VERSION) {
    const { data: { user } } = await supabase.auth.getUser();
    const acceptedAt = user?.user_metadata?.terms_privacy_accepted_at;
    await supabase.auth.updateUser({
      data: {
        terms_privacy_policy_version: POLICY_VERSION,
        terms_privacy_accepted_at: typeof acceptedAt === "string" ? acceptedAt : new Date().toISOString(),
      },
    });
    destination.searchParams.delete("policy_version");
  }

  return NextResponse.redirect(destination);
}