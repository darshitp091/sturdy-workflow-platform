import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import ts from "typescript";

const directory = path.dirname(fileURLToPath(import.meta.url));
const sourcePath = path.join(directory, "..", "lib", "safe-next-path.ts");
const source = fs.readFileSync(sourcePath, "utf8");
const output = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ES2022, target: ts.ScriptTarget.ES2020 },
}).outputText;
const compiledModule = await import(`data:text/javascript;base64,${Buffer.from(output).toString("base64")}`);
const { getSafeNextPath } = compiledModule;

assert.equal(getSafeNextPath("/support?category=bug#new-request"), "/support?category=bug#new-request");
assert.equal(getSafeNextPath("/"), "/");
assert.equal(getSafeNextPath("https://attacker.example"), "/dashboard");
assert.equal(getSafeNextPath("//attacker.example"), "/dashboard");
assert.equal(getSafeNextPath("/%5Cattacker.example"), "/dashboard");
assert.equal(getSafeNextPath("/\\attacker.example"), "/dashboard");
assert.equal(getSafeNextPath("/%2e%2e//attacker.example"), "/dashboard");
assert.equal(getSafeNextPath("/%0D%0ALocation:%20https://attacker.example"), "/dashboard");

console.log("safe next-path checks passed");