import assert from "node:assert/strict";
import { runInNewContext } from "node:vm";
import { readFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";
import ts from "typescript";

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const readFrontend = (path) => readFile(join(frontendRoot, path), "utf8");

test("root layout wires the supplied GTM container and Vercel analytics components", async () => {
  const [layout, clientComponent, packageJson] = await Promise.all([
    readFrontend("app/layout.tsx"),
    readFrontend("components/site-analytics.tsx"),
    readFrontend("package.json").then(JSON.parse),
  ]);

  assert.ok(layout.includes('gtmId="GTM-N2H37GSP"'));
  assert.ok(layout.includes("<SiteAnalytics />"));
  assert.ok(clientComponent.startsWith('"use client";'));
  assert.ok(clientComponent.includes("<Analytics beforeSend={filterPrivatePageAnalyticsEvent} />"));
  assert.ok(clientComponent.includes("<SpeedInsights beforeSend={filterPrivatePageAnalyticsEvent} />"));
  assert.ok(packageJson.dependencies["@next/third-parties"]);
  assert.ok(packageJson.dependencies["@vercel/analytics"]);
  assert.ok(packageJson.dependencies["@vercel/speed-insights"]);
});

test("Vercel telemetry excludes private pages and redacts public URL details", async () => {
  const analytics = (await readFrontend("lib/analytics.ts")).replace(
    'import { SITE_ORIGIN } from "@/lib/seo";',
    'const SITE_ORIGIN = "https://www.usesturdy.online";',
  );
  const compiled = ts.transpileModule(analytics, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const sandboxModule = { exports: {} };

  runInNewContext(compiled, { URL, exports: sandboxModule.exports, module: sandboxModule });
  const filterEvent = sandboxModule.exports.filterPrivatePageAnalyticsEvent;
  const publicEvent = filterEvent({
    type: "pageview",
    url: "https://www.usesturdy.online/pricing?utm_source=campaign#plans",
  });

  assert.equal(filterEvent({ type: "pageview", url: "https://www.usesturdy.online/workflows/private-id?token=secret" }), null);
  assert.equal(filterEvent({ type: "vital", url: "https://www.usesturdy.online/settings?workspace=private-id" }), null);
  assert.equal(publicEvent.type, "pageview");
  assert.equal(publicEvent.url, "https://www.usesturdy.online/pricing");
  assert.equal(filterEvent({ type: "pageview", url: "https://www.usesturdy.online/settings-help?from=campaign" }).url,
    "https://www.usesturdy.online/settings-help");
});

test("privacy policy distinguishes GTM from configured Google Analytics and discloses Vercel telemetry", async () => {
  const privacy = await readFrontend("app/privacy/page.tsx");

  assert.ok(privacy.includes("Vercel Web Analytics and Speed Insights"));
  assert.ok(privacy.includes("authenticated workspace, billing, checkout, and account-recovery routes"));
  assert.ok(privacy.includes("The container ID is not a Google Analytics measurement ID"));
  assert.ok(privacy.includes("AI prompts, credentials, or payment details"));
});