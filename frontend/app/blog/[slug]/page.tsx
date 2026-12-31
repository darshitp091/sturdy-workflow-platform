import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";

import { SiteFooter, SiteHeader } from "@/components/site-chrome";
import { BLOG_POSTS, formatBlogDate, getBlogPost } from "@/lib/blog";
import { publicPageMetadata, SITE_NAME, SITE_ORIGIN } from "@/lib/seo";

type BlogPostPageProps = { params: Promise<{ slug: string }> };

export const dynamicParams = false;

export function generateStaticParams() {
  return BLOG_POSTS.map((post) => ({ slug: post.slug }));
}

export async function generateMetadata({ params }: BlogPostPageProps): Promise<Metadata> {
  const { slug } = await params;
  const post = getBlogPost(slug);
  if (!post) {
    return { title: "Article not found", robots: { index: false, follow: false } };
  }

  const pageMetadata = publicPageMetadata(post.title, post.summary, `/blog/${post.slug}`);
  return {
    ...pageMetadata,
    openGraph: {
      ...pageMetadata.openGraph,
      type: "article",
      publishedTime: post.publishedAt,
      modifiedTime: post.updatedAt,
    },
  };
}

export default async function BlogPostPage({ params }: BlogPostPageProps) {
  const { slug } = await params;
  const post = getBlogPost(slug);
  if (!post) notFound();

  const articleUrl = new URL(`/blog/${post.slug}`, SITE_ORIGIN).toString();
  const structuredData = JSON.stringify({
    "@context": "https://schema.org",
    "@type": "Article",
    headline: post.title,
    description: post.summary,
    datePublished: post.publishedAt,
    dateModified: post.updatedAt,
    inLanguage: "en",
    mainEntityOfPage: { "@type": "WebPage", "@id": articleUrl },
    author: { "@type": "Organization", name: SITE_NAME, url: SITE_ORIGIN },
    publisher: {
      "@type": "Organization",
      name: SITE_NAME,
      url: SITE_ORIGIN,
      logo: { "@type": "ImageObject", url: `${SITE_ORIGIN}/sturdy-mark.svg` },
    },
  }).replace(/</g, "\\u003c");

  return (
    <main className="marketing-page blog-page">
      <SiteHeader />
      <article className="blog-article content-width">
        <script type="application/ld+json" dangerouslySetInnerHTML={{ __html: structuredData }} />
        <header className="blog-article-header">
          <Link className="blog-back-link" href="/blog">← All articles</Link>
          <p className="blog-category">{post.category}</p>
          <h1>{post.title}</h1>
          <p className="blog-article-summary">{post.summary}</p>
          <div className="blog-byline">
            <span>By {SITE_NAME}</span>
            <time dateTime={post.publishedAt}>{formatBlogDate(post.publishedAt)}</time>
          </div>
        </header>
        <div className="blog-prose">
          {post.sections.map((section) => (
            <section key={section.heading}>
              <h2>{section.heading}</h2>
              {section.paragraphs?.map((paragraph, index) => <p key={`${section.heading}-${index}`}>{paragraph}</p>)}
              {section.bullets && (
                <ul>
                  {section.bullets.map((bullet) => <li key={bullet}>{bullet}</li>)}
                </ul>
              )}
              {section.table && (
                <div className="blog-table-scroll" role="region" aria-label={`${section.heading} comparison table`} tabIndex={0}>
                  <table>
                    <thead>
                      <tr>{section.table.headers.map((header) => <th key={header} scope="col">{header}</th>)}</tr>
                    </thead>
                    <tbody>
                      {section.table.rows.map((row) => (
                        <tr key={row[0]}>{row.map((cell, index) => <td key={`${row[0]}-${index}`}>{cell}</td>)}</tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </section>
          ))}
        </div>
        <p className="blog-review-note">{post.reviewNote}</p>
        <aside className="blog-references" aria-labelledby="blog-references-title">
          <h2 id="blog-references-title">Sources and further reading</h2>
          <ul>
            {post.references.map((reference) => (
              <li key={reference.url}><a href={reference.url}>{reference.label}</a></li>
            ))}
          </ul>
        </aside>
        <section className="blog-next-step" aria-labelledby="blog-next-title">
          <div>
            <p className="section-label">Keep exploring</p>
            <h2 id="blog-next-title">See Sturdy’s current workflow capabilities.</h2>
          </div>
          <div className="blog-next-links">
            <Link className="button button-primary" href="/product">Product overview</Link>
            <Link className="button button-secondary" href="/pricing">View pricing</Link>
          </div>
        </section>
      </article>
      <SiteFooter />
    </main>
  );
}