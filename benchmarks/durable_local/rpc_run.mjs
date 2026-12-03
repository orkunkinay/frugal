import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const folder = fileURLToPath(new URL(".", import.meta.url));
const require = createRequire(join(process.env.FRUGAL_D1_NODE_ROOT, "package.json"));
const { Miniflare } = require("miniflare");
const fixture = join(folder, "rpc_fixture.mjs");
const candidate = join(folder, "rpc_candidate.mjs");
const fallback = existsSync(candidate) ? {} : { contents: "export const readCombined = null;" };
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
  durableObjects: { CATALOG: { className: "Catalogue", useSQLite: true } },
  durableObjectsPersist: false,
});

async function send(arm, scope, query, allowed = true) {
  const headers = allowed ? { authorization: `Bearer fixture-${scope}` } : {};
  const response = await mf.dispatchFetch(`http://local.invalid/${arm}/${scope}/${query}`, { headers });
  return { status: response.status, ...await response.json() };
}

async function arm(variant) {
  const cases = {
    full: await send(variant, "alpha", "full"),
    ordered: await send(variant, "beta", "ordered"),
    single: await send(variant, "alpha", "single"),
    empty: await send(variant, "beta", "empty"),
    fault: await send(variant, "alpha", "fault"),
    invalid: await send(variant, "alpha", "unknown"),
    denied: await send(variant, "beta", "full", false),
  };
  const repeated = await Promise.all(Array.from({ length: 8 }, () => send(variant, "alpha", "full")));
  return { cases, repeated };
}

try {
  const available = await (await mf.dispatchFetch("http://local.invalid/available")).json();
  process.stdout.write(JSON.stringify({
    baseline: await arm("baseline"), batch: available ? await arm("batch") : null,
    view: available ? await arm("view") : null,
  }));
} finally {
  await mf.dispose();
}
