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
    "/about",
    "/product",
    "/pricing",
    "/security",
    "/terms",
    "/privacy",
    "/refunds",
    "/ai-usage",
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
    "app/login/page.tsx",
    "app/signup/page.tsx",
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
  for (const path of ["/login", "/signup", "/reset-password", "/update-password", "/trial", "/checkout", "/dashboard"]) {
    assert.ok(!indexablePaths.includes(path), `${path} must not appear in the sitemap`);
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