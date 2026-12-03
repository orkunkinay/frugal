import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(join(process.env.FRUGAL_D1_NODE_ROOT, "package.json"));
const { Miniflare } = require("miniflare");
const worker = new URL("./kv_list_worker.mjs", import.meta.url);
const protocol = new URL("../../rsi/cloudflare-kv-list-metadata-protocol-v1.json", import.meta.url);
const { scenarios } = JSON.parse(readFileSync(protocol, "utf8")).suites["cloudflare-kv-list-metadata"];

function entry(name, title, kind = "projected", scope = "visible", padding = 256) {
  return [scope, name, { title, revision: 7, detail: "d".repeat(padding) }, kind];
}

const stable = Array.from({ length: 11 }, (_, number) =>
  entry(`key-${String(number).padStart(2, "0")}`, `Entry ${number}`));
const fixtures = {
  "stable-catalog": { entries: [...stable, entry("hidden", "private", "unprojected", "private")], pageLimit: 4 },
  "rolling-migration": { entries: [
    entry("a", "ready"), entry("b", "ready second"), entry("c", "ready third"),
    entry("d", "one legacy entry", "legacy"), entry("e", "not yet migrated", "unprojected"),
    entry("f", "🚲".repeat(280))
  ], pageLimit: 2 },
  "unauthorized": { entries: stable.slice(0, 2), viewer: "denied", pageLimit: 1 },
  "empty-prefix": { entries: [entry("hidden", "private", "unprojected", "private")], pageLimit: 2 },
  "current-required": { entries: stable.slice(0, 2), freshnessReviewed: false, injectProjectionLag: true, pageLimit: 2 },
  "blind-projection-counterexample": { entries: stable.slice(0, 2), injectProjectionLag: true, pageLimit: 2 }
};

const mf = new Miniflare({
  modules: true,
  scriptPath: fileURLToPath(worker),
  compatibilityDate: "2026-07-30",
  cf: false,
  host: "127.0.0.1",
  port: 0,
  kvNamespaces: ["DATA"],
  kvPersist: false,
  bindings: { MODE: process.env.FRUGAL_KV_LIST_MODE }
});
try {
  const rows = {};
  for (const name of scenarios) {
    if (!fixtures[name]) throw new Error("Frozen KV listing scenario is unavailable");
    const scenario = { viewer: "authorized", freshnessReviewed: true, ...fixtures[name], prefix: name };
    const response = await mf.dispatchFetch("http://local.invalid", { method: "POST", body: JSON.stringify(scenario) });
    if (!response.ok) throw new Error(`Local KV listing failed with status ${response.status}`);
    rows[name] = await response.json();
  }
  process.stdout.write(JSON.stringify(rows));
} finally {
  await mf.dispose();
}
