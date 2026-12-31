import assert from "node:assert/strict";
import { access, readFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const readFrontend = (path) => readFile(join(frontendRoot, path), "utf8");

test("SEO config lists only published canonical public routes", async () => {
  const config = JSON.parse(await readFrontend("lib/seo-config.json"));
  assert.equal(config.origin, "https://www.usesturdy.online");
  assert.equal(config.name, "Sturdy");
  assert.match(config.description, /Sturdy is a workflow automation platform/);
  assert.deepEqual(config.indexablePaths, [
    "/",
    "/login",
    "/signup",
    "/about",
    "/product",
    "/pricing",
    "/security",
    "/terms",
    "/privacy",
    "/refunds",
    "/ai-usage",
    "/blog",
  ]);

  for (const path of config.indexablePaths) {
    const page = path === "/" ? "app/page.tsx" : `app${path}/page.tsx`;
    await access(join(frontendRoot, page));
  }
});

test("robots and sitemap use the canonical host and public route config", async () => {
  const [robots, sitemap, seo] = await Promise.all([
    readFrontend("app/robots.ts"),
    readFrontend("app/sitemap.ts"),
    readFrontend("lib/seo.ts"),
  ]);

  assert.ok(robots.includes('allow: "/"'));
  assert.ok(robots.includes("/sitemap.xml"));
  assert.ok(sitemap.includes("INDEXABLE_PATHS"));
  assert.ok(sitemap.includes("SITE_ORIGIN"));
  assert.ok(seo.includes("alternates: { canonical: path }"));
  assert.ok(seo.includes("openGraph:"));
  assert.ok(seo.includes("twitter:"));
});

test("account, checkout, and workspace routes stay out of search indexes", async () => {
  const noIndexFiles = [
    "app/reset-password/page.tsx",
    "app/update-password/layout.tsx",
    "app/trial/page.tsx",
    "app/checkout/page.tsx",
    "app/(workspace)/layout.tsx",
  ];

  for (const path of noIndexFiles) {
    const source = await readFrontend(path);
    assert.ok(source.includes("index: false"), `${path} must disable indexing`);
    assert.ok(source.includes("follow: false"), `${path} must disable link following`);
  }

  const { indexablePaths } = JSON.parse(await readFrontend("lib/seo-config.json"));
  for (const path of ["/reset-password", "/update-password", "/trial", "/checkout", "/dashboard"]) {
    assert.ok(!indexablePaths.includes(path), `${path} must not appear in the sitemap`);
  }
});

test("public auth entry pages have canonical indexable metadata", async () => {
  const [login, signup] = await Promise.all([
    readFrontend("app/login/page.tsx"),
    readFrontend("app/signup/page.tsx"),
  ]);

  assert.ok(login.includes("publicPageMetadata("));
  assert.ok(login.includes('"Sign in to Sturdy"'));
  assert.ok(login.includes('"/login"'));
  assert.ok(signup.includes("publicPageMetadata("));
  assert.ok(signup.includes('"Create a Sturdy workspace"'));
  assert.ok(signup.includes('"/signup"'));
  assert.ok(!login.includes("index: false"));
  assert.ok(!signup.includes("index: false"));
});

test("About and public policy pages remain indexable", async () => {
  const paths = ["/about", "/terms", "/privacy", "/refunds"];
  const config = JSON.parse(await readFrontend("lib/seo-config.json"));

  for (const path of paths) {
    assert.ok(config.indexablePaths.includes(path), `${path} must be listed in the sitemap`);
    const source = await readFrontend(`app${path}/page.tsx`);
    assert.ok(!source.includes("index: false"), `${path} must not disable indexing`);
  }
});

test("blog articles are useful, sourced, canonical, and included in the sitemap", async () => {
  const posts = JSON.parse(await readFrontend("lib/blog-posts.json"));
  const slugs = posts.map((post) => post.slug);

  assert.deepEqual(slugs, [
    "workflow-automation-tools-2027",
    "sturdy-vs-zapier-make-n8n",
    "small-team-lead-handoff-with-sheets-and-slack",
  ]);
  assert.match(posts[0].title, /^Best .*Automation Tools for 2027\?/);

  for (const post of posts) {
    assert.ok(post.title && post.summary, `${post.slug} needs a title and summary`);
    assert.match(post.publishedAt, /^2026-12-31$/);
    assert.equal(post.updatedAt, post.publishedAt);
    assert.ok(post.sections.length >= 4, `${post.slug} needs substantial article sections`);
    assert.ok(post.references.length >= 2, `${post.slug} needs primary sources`);
    assert.ok(post.references.every((reference) => /^https:\/\//.test(reference.url)));
  }

  const [index, article, sitemap, footer, llms] = await Promise.all([
    readFrontend("app/blog/page.tsx"),
    readFrontend("app/blog/[slug]/page.tsx"),
    readFrontend("app/sitemap.ts"),
    readFrontend("components/site-chrome.tsx"),
    readFrontend("public/llms.txt"),
  ]);

  assert.ok(index.includes("BLOG_POSTS"));
  assert.ok(article.includes("generateStaticParams"));
  assert.ok(article.includes("publicPageMetadata"));
  assert.ok(article.includes('"@type": "Article"'));
  assert.ok(sitemap.includes("BLOG_POSTS"));
  assert.ok(sitemap.includes("lastModified"));
  assert.ok(footer.includes('href="/blog">Blog</Link>'));
  assert.ok(llms.includes("https://www.usesturdy.online/blog"));
  for (const slug of slugs) {
    assert.ok(llms.includes(`https://www.usesturdy.online/blog/${slug}`));
  }
});

test("llms.txt gives factual product, AI, pricing, trial, and policy information", async () => {
  const llms = await readFrontend("public/llms.txt");
  for (const expected of [
    "Only actions marked runnable",
    "Drafts are not saved or executed automatically",
    "organization-managed key",
    "1,000 for Standard and 5,000 for Pro",
    "$470.40 billed annually",
    "$1,238.40 billed annually",
    "one seven-day trial",
    "The product and website name is **Sturdy**",
    "https://www.usesturdy.online/about",
    "Supabase REST insert/bounded read",
    "does not read connected app records",
    "https://www.usesturdy.online/terms",
    "https://www.usesturdy.online/privacy",
    "https://www.usesturdy.online/refunds",
  ]) {
    assert.ok(llms.includes(expected), `llms.txt must include ${expected}`);
  }
});

test("product page exposes direct answers and site schema stays factual", async () => {
  const [about, footer, product, layout] = await Promise.all([
    readFrontend("app/about/page.tsx"),
    readFrontend("components/site-chrome.tsx"),
    readFrontend("app/product/page.tsx"),
    readFrontend("app/layout.tsx"),
  ]);

  assert.ok(about.includes("About Sturdy"));
  assert.ok(footer.includes('href="/about">About Sturdy</Link>'));
  assert.ok(!footer.includes("Coming soon"));
  assert.ok(product.includes("Can every app in the catalog run in a workflow?"));
  assert.ok(product.includes("Which workflow actions does Sturdy support?"));
  assert.ok(product.includes("Can a workflow use data from an earlier step?"));
  assert.ok(product.includes("Does the AI workflow builder run the workflow it creates?"));
  assert.ok(product.includes("Who can manage AI provider keys?"));
  assert.ok(layout.includes('"@type": "WebSite"'));
  assert.ok(layout.includes('type="application/ld+json"'));
  assert.ok(!layout.includes("SoftwareApplication"));
  assert.ok(!layout.includes("aggregateRating"));
});