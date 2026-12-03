import { createRequire } from "node:module";
import { mock } from "node:test";
import { setImmediate } from "node:timers/promises";
import { resolve } from "node:path";

const require = createRequire(resolve(process.env.FRUGAL_TANSTACK_NODE_ROOT, "package.json"));
const { environmentManager, focusManager, onlineManager, QueryClient, QueryObserver } = require("@tanstack/query-core");

const fixtures = {
  "long-hidden": {interval: 10, latency: 2, maxAge: 13, maxWait: 3, end: 100,
    changes: [[11,false],[79,true]], reads: [8,10,79,81,84,90,96]},
  "strict-first-frame": {interval: 10, latency: 2, maxAge: 13, maxWait: 0, end: 100,
    changes: [[11,false],[79,true]], reads: [79,84,90]},
  "background-essential": {interval: 10, latency: 2, maxAge: 13, maxWait: 2, end: 100,
    changes: [[11,false],[79,true]], reads: [19,26,34,62,79,95]},
  "stable-visible": {interval: 10, latency: 2, maxAge: 13, maxWait: 3, end: 100,
    changes: [], reads: [8,10,19,23,33,52,69,83,96]},
  "short-focus": {interval: 10, latency: 2, maxAge: 6, maxWait: 2, end: 50,
    changes:[[3,false],[6,true],[8,false],[11,true],[14,false],[16,true],[18,false],[21,true],[22,false],[26,true]],
    reads:[6,11,16,21,26,32,39,48]},
  "slow-return": {interval: 10, latency: 7, maxAge: 20, maxWait: 4, end: 100,
    changes: [[11,false],[79,true]], reads: [79,90,95]},
  "unknown-hidden-demand": {interval: 10, latency: 2, maxAge: 13, maxWait: 3, end: 100,
    changes: [[11,false],[79,true]], reads: [8,10,79,81,84,90,96], complete: false},
  "brief-hidden": {interval: 10, latency: 2, maxAge: 13, maxWait: 2, end: 50,
    changes: [[4,false],[7,true],[15,false],[18,true]], reads: [7,8,18,20,29,37,48]},
};

async function simulate(fixture, background) {
  mock.timers.enable({ apis: ["Date", "setTimeout", "setInterval"], now: 1000 });
  environmentManager.setIsServer(() => false);
  onlineManager.setOnline(true);
  focusManager.setFocused(true);
  const client = new QueryClient();
  client.mount();
  const queryKey = ["illustrative-data"];
  const operations = [];
  const trace = [];
  const view = new QueryObserver(client, {
    queryKey, staleTime: fixture.maxAge, gcTime: Infinity,
    refetchOnMount: false, refetchOnReconnect: false, refetchOnWindowFocus: true,
    refetchInterval: fixture.interval, refetchIntervalInBackground: background, retry: false,
    initialData: {sampled: 0},
    queryFn: () => {
      const start = Date.now() - 1000;
      operations.push(start);
      return new Promise((resolve) => setTimeout(() => resolve({sampled: start}), fixture.latency));
    },
  });
  const unsubscribe = view.subscribe(() => {});
  try {
    const changes = new Map(fixture.changes);
    for (let time = 0; time <= fixture.end; time++) {
      if (time) mock.timers.tick(1);
      if (changes.has(time)) focusManager.setFocused(changes.get(time));
      await setImmediate();
      trace.push(client.getQueryData(queryKey).sampled);
    }
    const waits = fixture.reads.map((read) => {
      if (read + fixture.maxWait > fixture.end) throw new Error("demand extends past horizon");
      for (let time = read; time <= read + fixture.maxWait; time++) {
        if (time - trace[time] <= fixture.maxAge) return time - read;
      }
      return null;
    });
    return { operations, waits, complete: fixture.complete ?? true,
      failures: waits.filter(wait => wait === null).length };
  } finally {
    unsubscribe();
    client.unmount();
    client.clear();
    mock.timers.reset();
  }
}

for (let index = 0; index < 24; index++) {
  const wake = 28 + (index * 3) % 51;
  const interval = 9 + index % 5;
  fixtures[`window-${String(index).padStart(2, "0")}`] = {
    interval, latency: 1 + index % 7, maxAge: interval + 7 - index % 3, maxWait: index % 8, end: 120,
    changes: [[12,false],[wake,true]],
    reads: [6, wake, wake + 4, wake + 14, 95],
    complete: index % 11 !== 0,
  };
}
const results = {};
const mode = process.argv[2];
if (!["background", "paused"].includes(mode)) throw new Error("choose a known visibility policy");
for (const [name, fixture] of Object.entries(fixtures)) {
  results[name] = await simulate(fixture, mode === "background");
}
process.stdout.write(JSON.stringify(results));
