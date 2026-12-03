import { existsSync } from "node:fs";
import { createRequire } from "node:module";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const folder = fileURLToPath(new URL(".", import.meta.url));
const require = createRequire(join(process.env.FRUGAL_D1_NODE_ROOT, "package.json"));
const { Miniflare, Response } = require("miniflare");
const fixturePath = join(folder, "routing_fixture.mjs");
const candidatePath = join(folder, "routing_candidate.mjs");
const fallback = existsSync(candidatePath) ? {} : { contents: "export const shortcut = null;" };
const trackers = new Map();
const mf = new Miniflare({
  modulesRoot: folder,
  modules: [
    { type: "ESModule", path: fixturePath },
    { type: "ESModule", path: candidatePath, ...fallback },
  ],
  compatibilityDate: "2026-07-30",
  cf: false,
  host: "127.0.0.1",
  port: 0,
  durableObjects: { CATALOG: { className: "RefreshObject", useSQLite: true } },
  durableObjectsPersist: false,
  serviceBindings: {
    async RECORDER(request) {
      const [arm, kind, action] = new URL(request.url).pathname.slice(1).split("/");
      const state = trackers.get(arm);
      if (kind === "hold") {
        state.holds += 1;
        state.entered.resolve();
        await state.release.promise;
      } else {
        state.forwarded.push(action);
        if (action === "summary") state.summaryForwarded.resolve();
        if (action === "independent" && ++state.probeForwards === 12) state.probesForwarded.resolve();
      }
      return new Response(null, { status: 204 });
    },
  },
});

async function send(arm, action, authorised = true) {
  const headers = authorised ? { authorization: "Bearer fixture" } : {};
  const response = await mf.dispatchFetch(`http://local.invalid/${arm}/${action}`, {
    headers, signal: AbortSignal.timeout(4000),
  });
  return { status: response.status, body: await response.json(), cache: response.headers.get("cache-control"),
    content: response.headers.get("content-type") };
}

async function run(arm) {
  const tracker = {
    holds: 0, probeForwards: 0, forwarded: [], entered: Promise.withResolvers(), release: Promise.withResolvers(),
    summaryForwarded: Promise.withResolvers(), probesForwarded: Promise.withResolvers(),
  };
  trackers.set(arm, tracker);
  let released = false;
  let summaryBefore = false;
  const refresh = send(arm, "refresh");
  // Keep all pending operations observed even when a local fixture errors.
  refresh.catch(() => {});
  try {
    await Promise.race([tracker.entered.promise, refresh]);
    const summary = send(arm, "summary").then((reply) => {
      summaryBefore = !released;
      return reply;
    });
    summary.catch(() => {});
    await Promise.race([tracker.summaryForwarded.promise, summary]);
    let early = 0;
    const probes = Array.from({ length: 12 }, () => send(arm, "independent").then((reply) => {
      early += !released;
      return reply;
    }));
    const finishedProbes = Promise.all(probes);
    finishedProbes.catch(() => {});
    if (arm === "candidate") {
      await finishedProbes;
    } else {
      await Promise.race([tracker.probesForwarded.promise, finishedProbes]);
    }
    const forbidden = await send(arm, "independent", false);
    const missing = await send(arm, "missing");
    released = true;
    tracker.release.resolve();
    const [refreshReply, stateReply, probeReplies] = await Promise.all([refresh, summary, finishedProbes]);
    return { refresh: refreshReply, summary: stateReply, probes: probeReplies, forbidden, missing, early,
      summary_before_release: summaryBefore, holds: tracker.holds, forwarded: tracker.forwarded.sort() };
  } finally {
    tracker.release.resolve();
  }
}

try {
  const { body } = await send("candidate", "available");
  process.stdout.write(JSON.stringify({ baseline: await run("baseline"), candidate: body.available ? await run("candidate") : null }));
} finally {
  await mf.dispose();
}
