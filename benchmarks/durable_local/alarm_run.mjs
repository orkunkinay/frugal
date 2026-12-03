import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const folder = fileURLToPath(new URL(".", import.meta.url));
const require = createRequire(join(process.env.FRUGAL_D1_NODE_ROOT, "package.json"));
const { Miniflare } = require("miniflare");
const fixtureFile = join(folder, "alarm_fixture.mjs");
const candidateFile = join(folder, "alarm_candidate.mjs");
const fallback = existsSync(candidateFile) ? {} : { contents: "export const schedule = null;" };
const config = {
  name: "alarm-study",
  modulesRoot: folder,
  modules: [
    { type: "ESModule", path: fixtureFile },
    { type: "ESModule", path: candidateFile, ...fallback },
  ],
  compatibilityDate: "2026-07-30",
  cf: false,
  host: "127.0.0.1",
  port: 0,
  durableObjects: { CLOCK: { className: "AlarmSchedule", useSQLite: true } },
  durableObjectsPersist: false,
};
const mf = new Miniflare(config);
const future = Date.now() + 86_400_000;

async function step(test, guarded, times, parallel = false) {
  const name = `${guarded ? "guarded" : "baseline"}-${test}`;
  const commands = times.map((offset) => offset === null ? null : future + offset);
  const response = await mf.dispatchFetch("http://local.invalid", {
    method: "POST",
    body: JSON.stringify({ name, guarded, commands, parallel }),
  });
  if (!response.ok) throw new Error(`Local alarm fixture failed with status ${response.status}`);
  return response.json();
}

function report(result) {
  if (!result) return null;
  return {
    reads: result.reads,
    writes: result.writes,
    states: result.states.map(({ time }) => time === null ? null : time - future),
  };
}

async function arm(guarded) {
  const unique = Array.from({ length: 24 }, (_, index) => index * 2);
  const duplicate = await step("duplicate", guarded, Array(64).fill(10));
  if (!duplicate) return null;
  const ordinary = {
    duplicate: report(duplicate),
    unique: report(await step("unique", guarded, unique)),
    changes: report(await step("changes", guarded, [8, 8, 12, 12, 3, null, 3, 1, 1])),
    concurrent: report(await step("parallel", guarded, Array(16).fill(9), true)),
  };
  const first = await step("cold", guarded, [13]);
  const name = `${guarded ? "guarded" : "baseline"}-cold`;
  await mf.unsafeEvictDurableObject("alarm-study", "AlarmSchedule", { name });
  const second = await step("cold", guarded, [13, 17]);
  const cold = {
    reads: first.reads + second.reads,
    writes: first.writes + second.writes,
    states: [...report(first).states, ...report(second).states],
    evicted: first.states[0].instance !== second.states[0].instance,
  };
  return { ...ordinary, cold };
}

try {
  process.stdout.write(JSON.stringify({ baseline: await arm(false), candidate: await arm(true) }));
} finally {
  await mf.dispose();
}
