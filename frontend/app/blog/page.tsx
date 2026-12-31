import Link from "next/link";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { BLOG_POSTS, formatBlogDate } from "@/lib/blog";
import { publicPageMetadata } from "@/lib/seo";

export const metadata = publicPageMetadata(
  "Sturdy blog: workflow automation guides",
  "Sourced guides for choosing workflow automation tools, planning safe handoffs, and understanding what Sturdy supports today.",
  "/blog",
);

export default function BlogIndexPage() {
  return (
    <main className="marketing-page blog-page">
      <SiteHeader />
      <section className="info-hero content-width blog-index-hero">
        <p className="section-label">Sturdy resources</p>
        <h1>Practical automation, clearer decisions.</h1>
        <p>Source-linked guides for comparing workflow tools, designing safer handoffs, and checking what an automation can really do.</p>
      </section>
      <section className="content-width blog-index-content" aria-labelledby="blog-articles-title">
        <div className="blog-section-heading">
          <div>
            <p className="section-label">Field notes</p>
            <h2 id="blog-articles-title">Guides for teams that automate work</h2>
          </div>
          <p>Product features change. Each article identifies its sources and the date its claims were checked.</p>
        </div>
        <div className="blog-card-grid">
          {BLOG_POSTS.map((post) => (
            <article className="blog-card" key={post.slug}>
              <p className="blog-category">{post.category}</p>
              <h3><Link href={`/blog/${post.slug}`}>{post.title}</Link></h3>
              <p className="blog-card-summary">{post.summary}</p>
              <div className="blog-card-meta">
                <time dateTime={post.publishedAt}>{formatBlogDate(post.publishedAt)}</time>
                <Link href={`/blog/${post.slug}`} aria-label={`Read ${post.title}`}>Read guide <span aria-hidden="true">→</span></Link>
              </div>
            </article>
          ))}
        </div>
      </section>
      <SiteFooter />
    </main>
  );
}