import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(join(process.env.FRUGAL_D1_NODE_ROOT, "package.json"));
const { Miniflare } = require("miniflare");
const worker = new URL("./kv_read_worker.mjs", import.meta.url);
const protocol = new URL("../../rsi/cloudflare-kv-read-shapes-protocol-v1.json", import.meta.url);
const { controls } = JSON.parse(readFileSync(protocol, "utf8")).suites["cloudflare-kv-read-shapes"];

function distinct(size) {
  return Array.from({ length: size }, (_, index) => [ "public", `key-${index}`, `body-${index}`, index ]);
}

const unique = distinct(6);
const chunked = distinct(105);
const common = ["public", "shared", "public value", 1];
const member = ["member", "shared", "member value", 7];
const privateEntry = ["private", "shared", "private value", 9];
const accessWave = [
  ["private", "shared"], ["public", "shared"], ["member", "shared"], ["public", "absent"],
  ["member", "absent"], ["member", "shared"], ["public", "absent"], ["public", "shared"]
];
const fixtures = {
  "unique": { seed: unique, segments: [{ reads: unique.map((entry) => entry.slice(0, 2)) }] },
  "chunked": { seed: chunked, segments: [{ reads: chunked.map((entry) => entry.slice(0, 2)) }] },
  "scoped-duplicates": { seed: [common, member, privateEntry], viewer: "member", segments: [{ reads: accessWave }] },
  "separate-snapshots": { seed: [common], segments: [
    { reads: [["public", "shared"], ["public", "shared"]] },
    { mutations: [["public", "shared", "new value", 2]], reads: [["public", "shared"], ["public", "shared"]] },
    { mutations: [["public", "shared", null]], reads: [["public", "shared"], ["public", "shared"]] }
  ] },
  "unreviewed-freshness": { seed: [common], sameSnapshot: false, segments: [{ reads: [common.slice(0, 2), common.slice(0, 2)] }] },
  "cache-diagnostic": { seed: [common], requiresCacheDiagnostic: true, segments: [{ reads: [common.slice(0, 2), common.slice(0, 2)] }] },
  "raw-shape-counterexample": { seed: [common], testRawShape: true, segments: [{ reads: [common.slice(0, 2)] }] },
  "independent-failure": { seed: [common, member], viewer: "member", perKeyRecovery: true, fault: "unavailable", segments: [
    { reads: [common.slice(0, 2), ["member", "unavailable"], member.slice(0, 2), ["public", "absent"]] }
  ] }
};

const mf = new Miniflare({
  modules: true,
  scriptPath: fileURLToPath(worker),
  compatibilityDate: "2026-07-30",
  cf: false,
  host: "127.0.0.1",
  port: 0,
  kvNamespaces: ["PUBLIC_KV", "MEMBER_KV", "PRIVATE_KV"],
  kvPersist: false,
  bindings: { MODE: process.env.FRUGAL_KV_READ_MODE }
});
try {
  const rows = {};
  for (const name of Object.keys(controls)) {
    const configured = fixtures[name];
    if (!configured) throw new Error("Frozen KV scenario is unavailable");
    // Give each workload distinct physical keys while keeping its namespace and read ordering.
    const suffix = ([scope, key, ...value]) => [scope, `${name}/${key}`, ...value];
    const scenario = {
      viewer: "anonymous",
      sameSnapshot: true,
      ...configured,
      seed: configured.seed.map(suffix),
      fault: configured.fault ? `${name}/${configured.fault}` : null,
      segments: configured.segments.map((segment) => ({
        reads: segment.reads.map(suffix),
        mutations: (segment.mutations ?? []).map(suffix)
      }))
    };
    const response = await mf.dispatchFetch("http://local.invalid", { method: "POST", body: JSON.stringify(scenario) });
    if (!response.ok) throw new Error(`Local KV scenario failed with status ${response.status}`);
    rows[name] = await response.json();
  }
  process.stdout.write(JSON.stringify(rows));
} finally {
  await mf.dispose();
}
