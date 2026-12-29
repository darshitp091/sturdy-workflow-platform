import { publicPageMetadata } from "@/lib/seo";
import { HomeExperience } from "@/components/home-experience";

export const metadata = publicPageMetadata(
  "Workflow automation platform",
  "Sturdy helps teams design visual automations, create reviewable AI-assisted drafts for supported actions, and inspect workflow runs step by step.",
  "/",
);

export default function Home() {
  return <HomeExperience />;
}