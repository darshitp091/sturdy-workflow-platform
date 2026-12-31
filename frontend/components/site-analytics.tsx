"use client";

import { Analytics } from "@vercel/analytics/next";
import { SpeedInsights } from "@vercel/speed-insights/next";

import { filterPrivatePageAnalyticsEvent } from "@/lib/analytics";

export function SiteAnalytics() {
  return (
    <>
      <Analytics beforeSend={filterPrivatePageAnalyticsEvent} />
      <SpeedInsights beforeSend={filterPrivatePageAnalyticsEvent} />
    </>
  );
}