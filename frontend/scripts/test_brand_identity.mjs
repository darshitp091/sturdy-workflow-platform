import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import test from "node:test";

const frontendRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const projectRoot = resolve(frontendRoot, "..");
const glyphPath = 'd="M7 6h7a6 6 0 0 1 0 12h-1a5.5 5.5 0 0 0 0 11h9"';
const templateVariables = {
  confirmation: ["{{ .ConfirmationURL }}", "{{ .Token }}"],
  recovery: ["{{ .ConfirmationURL }}", "{{ .Token }}"],
  magic_link: ["{{ .ConfirmationURL }}", "{{ .Token }}"],
  invite: ["{{ .ConfirmationURL }}"],
  email_change: ["{{ .ConfirmationURL }}", "{{ .NewEmail }}", "{{ .Token }}"],
  reauthentication: ["{{ .Token }}"],
  password_changed: ["https://www.usesturdy.online/reset-password"],
  email_changed: ["{{ .OldEmail }}", "{{ .Email }}"],
};

test("website and favicon use the same Sturdy flow mark", async () => {
  const [component, favicon, emailAsset] = await Promise.all([
    readFile(join(frontendRoot, "components", "site-chrome.tsx"), "utf8"),
    readFile(join(frontendRoot, "app", "icon.svg"), "utf8"),
    readFile(join(frontendRoot, "public", "sturdy-mark.svg"), "utf8"),
  ]);

  assert.ok(component.includes(glyphPath));
  assert.ok(favicon.includes(glyphPath));
  assert.ok(emailAsset.includes(glyphPath));
});

for (const [name, requiredValues] of Object.entries(templateVariables)) {
  test(`${name} Auth email keeps its Sturdy brand and Supabase values`, async () => {
    const html = await readFile(join(projectRoot, "supabase", "templates", `${name}.html`), "utf8");

    assert.ok(html.includes("https://www.usesturdy.online/sturdy-mark.svg"));
    assert.ok(html.includes("Sturdy will never ask you to reply with your password or verification code."));
    for (const value of requiredValues) assert.ok(html.includes(value), `Missing ${value}`);
    assert.ok(!html.includes("●─●"));
  });
}