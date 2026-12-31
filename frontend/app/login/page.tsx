import { AuthForm } from "@/components/auth-form";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "Sign in to Sturdy",
  "Sign in to access your Sturdy workflow workspace and manage your automations.",
  "/login",
);

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ error?: string }>;
}) {
  const { error } = await searchParams;
  return <AuthForm mode="login" initialMessage={error} />;
}