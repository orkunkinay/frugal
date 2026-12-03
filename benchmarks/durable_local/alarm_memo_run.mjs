import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { setTimeout as wait } from "node:timers/promises";
import { fileURLToPath } from "node:url";

const folder = fileURLToPath(new URL(".", import.meta.url));
const require = createRequire(join(process.env.FRUGAL_D1_NODE_ROOT, "package.json"));
const { Miniflare } = require("miniflare");
const modules = ["alarm_memo_fixture.mjs", "alarm_fixture.mjs", "alarm_candidate.mjs", "alarm_memo_candidate.mjs"]
  .map((name) => {
    const path = join(folder, name);
    return existsSync(path) ? { type: "ESModule", path }
      : { type: "ESModule", path, contents: "export const makeScheduler = null;" };
  });
const mf = new Miniflare({
  name: "alarm-memo-study",
  modulesRoot: folder,
  modules,
  compatibilityDate: "2026-07-30",
  cf: false,
  host: "127.0.0.1",
  port: 0,
  durableObjects: {
    OBSERVED: { className: "ObservedAlarm", useSQLite: true },
    MEMO: { className: "MemoAlarm", useSQLite: true },
  },
  durableObjectsPersist: false,
});
const future = Date.now() + 86_400_000;

async function step(variant, name, times, parallel = false) {
  const response = await mf.dispatchFetch("http://local.invalid", {
    method: "POST",
    body: JSON.stringify({ variant, name, times, parallel }),
  });
  if (!response.ok) throw new Error(`Local alarm memo fixture failed with status ${response.status}`);
  return response.json();
}

function relative(offsets) {
  return offsets.map((offset) => offset === null ? null : future + offset);
}

function report(...results) {
  return {
    reads: results.reduce((total, result) => total + result.reads, 0),
    writes: results.reduce((total, result) => total + result.writes, 0),
    states: results.flatMap(({ states }) => states.map(({ time }) => time === null ? null : time - future)),
  };
}

async function fired(variant, count) {
  const until = Date.now() + 2000;
  while (Date.now() < until) {
    const { final } = await step(variant, "fire", []);
    if (final.runs === count && final.time === null) return final.runs;
    await wait(10);
  }
  throw new Error(`Local alarm did not reach run ${count}`);
}

async function arm(variant) {
  const duplicate = await step(variant, "duplicate", relative(Array(64).fill(10)));
  if (!duplicate) return null;
  const distinct = relative(Array.from({ length: 24 }, (_, index) => index * 2));
  const unique = report(await step(variant, "unique", distinct));
  const changes = report(await step(variant, "changes", relative([8, 8, 12, 12, 3, null, 3, 1, 1])));
  const concurrent = report(await step(variant, "parallel", relative(Array(16).fill(9)), true));

  const first = await step(variant, "cold", relative([13]));
  const objectClass = variant === "memo" ? "MemoAlarm" : "ObservedAlarm";
  await mf.unsafeEvictDurableObject("alarm-memo-study", objectClass, { name: "cold" });
  const second = await step(variant, "cold", relative([13, 17]));
  const cold = { ...report(first, second), evicted: first.final.instance !== second.final.instance };

  const due = Date.now() + 100;
  const initial = await step(variant, "fire", [due]);
  const firstRun = await fired(variant, 1);
  const repeated = await step(variant, "fire", [due]);
  const secondRun = await fired(variant, 2);
  const fire = { reads: initial.reads + repeated.reads, writes: initial.writes + repeated.writes,
    runs: [firstRun, secondRun] };
  return { duplicate: report(duplicate), unique, changes, concurrent, cold, fire };
}

try {
  process.stdout.write(JSON.stringify({ baseline: await arm("baseline"), candidate: await arm("memo") }));
} finally {
  await mf.dispose();
}
