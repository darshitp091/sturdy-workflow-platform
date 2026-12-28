import { publicPageMetadata } from "@/lib/seo";
import { HomeExperience } from "@/components/home-experience";

export const metadata = publicPageMetadata(
  "Workflow automation made clear",
  "Build visual workflow automations, inspect every execution step, and keep changes traceable with version history.",
  "/",
);

export default function Home() {
  return <HomeExperience />;
}