import type { Metadata } from "next";
import { GoogleTagManager } from "@next/third-parties/google";

import "./sturdy.css";
import "./visual-refresh.css";
import "./home-experience.css";
import "./platform-refresh.css";
import "./workspace-refresh.css";
import "./policy.css";
import "./legal.css";
import "./blog.css";
import "./readability.css";
import "./workspace-layout.css";

import { SITE_DESCRIPTION, SITE_NAME, SITE_ORIGIN } from "@/lib/seo";
import { SiteAnalytics } from "@/components/site-analytics";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_ORIGIN),
  title: {
    default: "Sturdy | Workflow automation made clear",
    template: "%s | Sturdy",
  },
  description: SITE_DESCRIPTION,
  applicationName: SITE_NAME,
  robots: { index: true, follow: true },
  openGraph: {
    type: "website",
    siteName: SITE_NAME,
    locale: "en_US",
  },
  twitter: { card: "summary" },
};

const structuredData = JSON.stringify({
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "WebSite",
      "@id": `${SITE_ORIGIN}/#website`,
      url: SITE_ORIGIN,
      name: SITE_NAME,
      description: SITE_DESCRIPTION,
      inLanguage: "en",
    },
  ],
}).replace(/</g, "\\u003c");

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <GoogleTagManager gtmId="GTM-N2H37GSP" />
      <body>
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: structuredData }} />
        {children}
        <SiteAnalytics />
      </body>
    </html>
  );
}