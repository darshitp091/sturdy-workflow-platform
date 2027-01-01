import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const builderPage = await readFile(join(frontendRoot, "app/(workspace)/workflows/new/ai/page.tsx"), "utf8");
const workspaceStyles = await readFile(join(frontendRoot, "app/workspace-refresh.css"), "utf8");
const browserTest = await readFile(join(frontendRoot, "scripts/test_workflow_editor.py"), "utf8");
const aiDocs = await readFile(join(frontendRoot, "../docs/sturdy-v1-ai.md"), "utf8");

test("AI builder keeps the UI focused without limiting backend-supported drafting", () => {
  assert.match(builderPage, /<form className="ai-composer-form" onSubmit=\{generateWorkflowDrafts\}>/);
  assert.match(builderPage, /const examples = \[/);
  assert.match(builderPage, /className="ai-example-chips" aria-label="Example prompts"/);
  assert.match(builderPage, /status\?\.prompt_usage/);
  assert.match(builderPage, /external AI service/);
  assert.match(builderPage, /\/ai\/status\?workspace_id=/);
  assert.match(builderPage, /\/ai\/workflow-drafts/);
  assert.doesNotMatch(builderPage, /Steps available to draft|Apps available to draft|App accounts|runnableApps\.map|ai-composer-app-capabilities|ai-composer-aside/);
  assert.match(browserTest, /What would you like to automate\?/);
  assert.match(browserTest, /Describe what you want to happen/);
  assert.doesNotMatch(browserTest, /What should your workflow take care of\?|Steps available to draft|Describe the workflow you want to build/);
  assert.match(aiDocs, /The composer keeps its interface focused and does not display an operation or app inventory/);
  assert.match(aiDocs, /Example prompts use the manual trigger and Edit Fields/);

  const layoutRule = workspaceStyles.match(/\.ai-composer-layout\s*\{[^}]*\}/)?.[0] ?? "";
  assert.match(layoutRule, /width: min\(840px/);
  assert.match(layoutRule, /grid-template-columns: minmax\(0, 1fr\)/);
});