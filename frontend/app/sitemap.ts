import type { MetadataRoute } from "next";

import { INDEXABLE_PATHS, SITE_ORIGIN } from "@/lib/seo";

export default function sitemap(): MetadataRoute.Sitemap {
  return INDEXABLE_PATHS.map((path) => ({
    url: new URL(path, SITE_ORIGIN).toString(),
  }));
}