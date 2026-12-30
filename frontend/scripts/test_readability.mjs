import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const readFrontend = (path) => readFile(join(frontendRoot, path), "utf8");

function lastRuleDeclarations(stylesheet, selector) {
  const rules = [...stylesheet.matchAll(/([^{}]+)\{([^{}]*)\}/g)];
  const matchingRules = rules.filter(([, ruleSelector]) => ruleSelector.split(",").some((item) => item.trim() === selector));
  return matchingRules.reverse().find(([, , declarations]) => /font-size\s*:/.test(declarations))?.[2] ?? "";
}

function assertMinimumFontSize(stylesheet, selector, minimum) {
  const declarations = lastRuleDeclarations(stylesheet, selector);
  const fontSize = declarations.match(/font-size:\s*(\d+(?:\.\d+)?)px/);
  assert.ok(fontSize, `Expected a font-size declaration for ${selector}`);
  assert.ok(Number(fontSize[1]) >= minimum, `${selector} should be at least ${minimum}px, got ${fontSize[1]}px`);
}

test("workspace header does not label the live product as a preview", async () => {
  const topbar = await readFrontend("components/workspace-topbar.tsx");
  assert.doesNotMatch(topbar, />\s*Preview</);
});

test("AI builder prompts, guidance, and actions use readable text sizes", async () => {
  const styles = await readFrontend("app/readability.css");
  for (const selector of [
    ".ai-composer-form textarea",
    ".ai-example-chips button",
    ".ai-composer-consent",
    ".ai-composer-app-capabilities li > small",
    ".ai-composer-disclosure",
  ]) {
    assertMinimumFontSize(styles, selector, 14);
  }
  assertMinimumFontSize(styles, ".ai-composer-form textarea", 16);
});

test("workspace navigation and product help remain readable", async () => {
  const styles = await readFrontend("app/readability.css");
  assertMinimumFontSize(styles, ".app-sidebar .nav-link", 14);
  assertMinimumFontSize(styles, ".settings-subnav button", 14);
  assertMinimumFontSize(styles, ".product-copilot-answer > p", 14);
});

test("public pricing, policy, and signup copy meet readable sizes", async () => {
  const styles = await readFrontend("app/readability.css");
  assertMinimumFontSize(styles, ".sturdy-home .meadow-nav nav a", 15);
  assertMinimumFontSize(styles, ".sturdy-home .meadow-copy > p:not(.meadow-badge)", 16);
  assertMinimumFontSize(styles, ".sturdy-home .case-copy p", 15);
  assertMinimumFontSize(styles, ".marketing-page .site-nav", 15);
  assertMinimumFontSize(styles, ".legal-document p", 16);
  assertMinimumFontSize(styles, ".signup-consent", 14);
  assertMinimumFontSize(styles, ".marketing-page:not(.sturdy-home) .price-card li", 14);
  assertMinimumFontSize(styles, ".pricing-period-options label", 14);
  assertMinimumFontSize(styles, ".pricing-savings-badge", 12);
  assertMinimumFontSize(styles, ".trial-billing-disclosure p", 14);
});