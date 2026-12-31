import { AuthForm } from "@/components/auth-form";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "Create a Sturdy workspace",
  "Create a Sturdy account to design visual workflows and review supported automation drafts.",
  "/signup",
);

export default function SignupPage() {
  return <AuthForm mode="signup" />;
}