import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const readFrontend = (path) => readFile(join(frontendRoot, path), "utf8");

function declarationsFor(stylesheet, selector) {
  const rules = [...stylesheet.matchAll(/([^{}]+)\{([^{}]*)\}/g)];
  return rules.filter(([, ruleSelector]) => ruleSelector.split(",").some((item) => item.trim() === selector))
    .map(([, , declarations]) => declarations)
    .join("\n");
}

test("workspace layout uses only the approved 8px spacing scale", async () => {
  const stylesheet = await readFrontend("app/workspace-layout.css");
  for (const [name, value] of [["1", 8], ["2", 16], ["3", 24], ["4", 32], ["5", 48]]) {
    assert.match(stylesheet, new RegExp(`--workspace-space-${name}:\\s*${value}px`));
  }
  const spacing = [...stylesheet.matchAll(/\b(?:gap(?:-[\w-]+)?|margin(?:-[\w-]+)?|padding(?:-[\w-]+)?)\s*:\s*([^;{}]+);/g)];
  const allowedPixels = new Set([0, 8, 16, 24, 32, 48]);
  for (const [, value] of spacing) {
    for (const [, pixels] of value.matchAll(/(-?\d+(?:\.\d+)?)px/g)) {
      assert.ok(allowedPixels.has(Number(pixels)), `Unexpected spacing value ${pixels}px in ${value.trim()}`);
    }
  }
});

test("Overview and Billing use the same stat-card layout", async () => {
  const stylesheet = await readFrontend("app/workspace-layout.css");
  const dashboard = await readFrontend("app/(workspace)/dashboard/page.tsx");
  const settings = await readFrontend("app/(workspace)/settings/page.tsx");
  assert.match(declarationsFor(stylesheet, ".workspace-stat-card"), /padding:\s*var\(--workspace-space-2\)/);
  assert.match(declarationsFor(stylesheet, ".billing-status-grid .workspace-stat-card > strong"), /font-size:\s*27px/);
  assert.match(dashboard, /className="workspace-stat-card dashboard-stat"/);
  assert.match(settings, /className="settings-value workspace-stat-card"/);
});

test("dashboard templates, app tiles, empty states, and navigation share aligned layout rules", async () => {
  const stylesheet = await readFrontend("app/workspace-layout.css");
  assert.match(declarationsFor(stylesheet, ".template-use-button"), /width:\s*100%/);
  assert.match(declarationsFor(stylesheet, ".dashboard-app-chip"), /height:\s*64px/);
  assert.match(declarationsFor(stylesheet, ".dashboard-app-logo"), /width:\s*32px/);
  assert.match(declarationsFor(stylesheet, ".dashboard-feed-empty"), /min-height:\s*128px/);
  assert.match(declarationsFor(stylesheet, ".app-sidebar .nav-link-active"), /box-shadow:/);
});

test("billing actions use equal-width columns and the live warning is distinct", async () => {
  const stylesheet = await readFrontend("app/workspace-layout.css");
  const settings = await readFrontend("app/(workspace)/settings/page.tsx");
  assert.match(declarationsFor(stylesheet, ".billing-checkout-actions"), /display:\s*grid/);
  assert.match(declarationsFor(stylesheet, ".billing-live-gate"), /border-left:/);
  assert.match(settings, /className="billing-live-gate"[^>]*><span className="billing-live-gate-icon" aria-hidden="true">/);
});

test("workspace activity count uses singular grammar for one event", async () => {
  const dashboard = await readFrontend("app/(workspace)/dashboard/page.tsx");
  assert.match(dashboard, /activity\.length === 1 \? "event" : "events"/);
});