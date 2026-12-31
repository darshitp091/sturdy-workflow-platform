import { SITE_ORIGIN } from "@/lib/seo";

const PRIVATE_ANALYTICS_PATHS = [
  "/ai-usage",
  "/auth",
  "/checkout",
  "/dashboard",
  "/history",
  "/integrations",
  "/reset-password",
  "/settings",
  "/support",
  "/trial",
  "/update-password",
  "/workflows",
];

export function filterPrivatePageAnalyticsEvent<T extends { url: string }>(event: T): T | null {
  const url = new URL(event.url, SITE_ORIGIN);
  const path = url.pathname.toLowerCase();
  const isPrivatePage = PRIVATE_ANALYTICS_PATHS.some((privatePath) => (
    path === privatePath || path.startsWith(`${privatePath}/`)
  ));

  if (isPrivatePage) {
    return null;
  }

  url.search = "";
  url.hash = "";

  return { ...event, url: url.toString() };
}