import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const folder = fileURLToPath(new URL(".", import.meta.url));
const require = createRequire(join(process.env.FRUGAL_D1_NODE_ROOT, "package.json"));
const { Miniflare } = require("miniflare");
const fixture = join(folder, "cursor_fixture.mjs");
const candidate = join(folder, "cursor_candidate.mjs");
const fallback = existsSync(candidate) ? {} : { contents: "export const boundedCursor = null;" };
const mf = new Miniflare({
  modulesRoot: folder,
  modules: [
    { type: "ESModule", path: fixture },
    { type: "ESModule", path: candidate, ...fallback },
  ],
  compatibilityDate: "2026-07-30",
  cf: false,
  host: "127.0.0.1",
  port: 0,
  durableObjects: { TABLES: { className: "CursorStudy", useSQLite: true } },
  durableObjectsPersist: false,
});

try {
  const report = {};
  for (const arm of ["baseline", "bounded", "indexed"]) {
    const response = await mf.dispatchFetch("http://local.invalid", {
      method: "POST",
      body: JSON.stringify({ arm }),
    });
    if (!response.ok) throw new Error(`Local cursor fixture failed with status ${response.status}`);
    report[arm] = await response.json();
  }
  process.stdout.write(JSON.stringify(report));
} finally {
  await mf.dispose();
}
