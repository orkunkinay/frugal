import { existsSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const packagePath = join(process.env.FRUGAL_D1_NODE_ROOT, "package.json");
const require = createRequire(packagePath);
const { Miniflare } = require("miniflare");
const fixturePath = new URL("./fixture.mjs", import.meta.url);
const candidatePath = new URL("./partial-index.sql", import.meta.url);
const candidate = existsSync(candidatePath) ? readFileSync(candidatePath, "utf8") : "";
const d1Databases = [5, 50, 95].flatMap((ratio) => ["unindexed", "full", "partial"].map(
  (variant) => `DB_${ratio}_${variant}`
));
const mf = new Miniflare({
  modules: true,
  scriptPath: fileURLToPath(fixturePath),
  compatibilityDate: "2026-07-30",
  cf: false,
  host: "127.0.0.1",
  port: 0,
  d1Databases,
  d1Persist: false,
  bindings: { PARTIAL_INDEX_SQL: candidate }
});
try {
  const result = await mf.dispatchFetch("http://local.invalid");
  if (!result.ok) throw new Error(`Local fixture failed with status ${result.status}`);
  process.stdout.write(JSON.stringify(await result.json()));
} finally {
  await mf.dispose();
}
