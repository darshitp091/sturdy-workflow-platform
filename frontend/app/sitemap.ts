import type { MetadataRoute } from "next";

import { BLOG_POSTS } from "@/lib/blog";
import { INDEXABLE_PATHS, SITE_ORIGIN } from "@/lib/seo";

export default function sitemap(): MetadataRoute.Sitemap {
  return [
    ...INDEXABLE_PATHS.map((path) => ({
      url: new URL(path, SITE_ORIGIN).toString(),
    })),
    ...BLOG_POSTS.map((post) => ({
      url: new URL(`/blog/${post.slug}`, SITE_ORIGIN).toString(),
      lastModified: new Date(`${post.updatedAt}T00:00:00.000Z`),
    })),
  ];
}