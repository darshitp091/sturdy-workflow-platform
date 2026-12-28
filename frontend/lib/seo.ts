import type { Metadata } from "next";

import siteConfig from "./seo-config.json";

export const SITE_ORIGIN = siteConfig.origin;
export const SITE_NAME = siteConfig.name;
export const SITE_DESCRIPTION = siteConfig.description;
export const INDEXABLE_PATHS = siteConfig.indexablePaths;

export function publicPageMetadata(title: string, description: string, path: string): Metadata {
  const url = new URL(path, SITE_ORIGIN).toString();
  const socialTitle = `${title} | ${SITE_NAME}`;

  return {
    title,
    description,
    alternates: { canonical: path },
    openGraph: {
      type: "website",
      siteName: SITE_NAME,
      title: socialTitle,
      description,
      url,
    },
    twitter: {
      card: "summary",
      title: socialTitle,
      description,
    },
  };
}