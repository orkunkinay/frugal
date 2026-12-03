import { createHash } from "node:crypto";
import { createRequire } from "node:module";
import { resolve } from "node:path";

const require = createRequire(resolve(process.env.FRUGAL_TANSTACK_NODE_ROOT, "package.json"));
const { environmentManager, focusManager, onlineManager, QueryClient, QueryObserver, timeoutManager } =
  require("@tanstack/query-core");
import { setImmediate } from "node:timers/promises";

class Clock {
  now = 0;
  nextId = 0;
  timers = new Map();
  intervalRegistrations = 0;
  intervalTicks = 0;

  add(callback, delay, interval = 0) {
    const id = ++this.nextId;
    this.timers.set(id, { at: this.now + delay, callback, interval });
    return id;
  }

  provider() {
    return {
      setTimeout: (callback, delay) => this.add(callback, delay),
      setInterval: (callback, delay) => {
        this.intervalRegistrations++;
        return this.add(() => {
          this.intervalTicks++;
          callback();
        }, delay, delay);
      },
      clearTimeout: (id) => this.timers.delete(id),
      clearInterval: (id) => this.timers.delete(id),
    };
  }

  async through(target) {
    for (;;) {
      const ready = [...this.timers]
        .filter(([, task]) => task.at <= target)
        .sort(([x, a], [y, b]) => a.at - b.at || x - y)[0];
      if (!ready) break;
      const [id, event] = ready;
      this.now = event.at;
      if (event.interval) event.at += event.interval;
      else this.timers.delete(id);
      event.callback();
      await setImmediate();
    }
    this.now = target;
  }
}

const FIXTURES = {
  aligned: { starts: [[0, "a"], [0, "b"], [0, "c"]], duration: 100 },
  staggered: { starts: [[0, "a"], [3, "b"], [7, "c"]], duration: 100 },
  churn: { starts: [[0, "a"], [3, "b"], [7, "c"]], ends: [[11, "a"], [28, "b"], [48, "c"]], duration: 100 },
  background: { starts: [[0, "a"], [0, "b"]], visibility: [[12, false], [77, true]], duration: 100 },
  "hidden-required": { starts: [[0, "a"], [0, "b"]], visibility: [[12, false], [77, true]], background: true, duration: 100 },
  slow: { starts: [[0, "a"], [3, "b"], [7, "c"]], latency: 14, duration: 100 },
};

async function simulate(fixture, strategy) {
  const clock = new Clock();
  const priorNow = Date.now;
  Date.now = () => 1000 + clock.now;
  timeoutManager.setTimeoutProvider(clock.provider());
  environmentManager.setIsServer(() => false);
  onlineManager.setOnline(true);
  focusManager.setFocused(true);
  const client = new QueryClient({ defaultOptions: { queries: { gcTime: Infinity, staleTime: Infinity, retry: false,
    refetchOnMount: false, refetchOnWindowFocus: false, refetchOnReconnect: false } } });
  client.mount();
  const fetches = [], samples = [], observers = new Map();
  const queryKey = ["shared", "public"];
  const options = {
    queryKey,
    queryFn: () => {
      const time = clock.now;
      fetches.push(time);
      return new Promise((resolve) => clock.add(() => resolve(Math.floor(time / 17)), fixture.latency ?? 2));
    },
    initialData: 0,
    refetchIntervalInBackground: fixture.background ?? false,
  };
  const subscribe = (poll) => new QueryObserver(client, {...options, refetchInterval: poll ? 10 : false}).subscribe(() => {});
  let owner;
  let active = 0;
  const events = [
    ...fixture.starts.map(([at, id]) => [at, () => {
      observers.set(id, subscribe(strategy === "individual"));
      if (++active === 1 && strategy === "shared") owner = subscribe(true);
    }]),
    ...(fixture.ends ?? []).map(([at, id]) => [at, () => {
      observers.get(id)();
      observers.delete(id);
      if (--active === 0 && owner) {
        owner();
        owner = undefined;
      }
    }]),
    ...(fixture.visibility ?? []).map(([at, focused]) => [at, () => focusManager.setFocused(focused)]),
    ...Array.from({ length: Math.ceil(fixture.duration / 2) }, (_, i) => [i * 2, () => {
      if (active) samples.push([clock.now, client.getQueryData(queryKey), client.getQueryState(queryKey).dataUpdatedAt - 1000]);
    }]),
  ].sort((a, b) => a[0] - b[0]);
  try {
    for (const [at, action] of events) {
      await clock.through(at);
      action();
      await setImmediate();
    }
    await clock.through(fixture.duration);
    return { fetches, samples, ticks: clock.intervalTicks, registrations: clock.intervalRegistrations };
  } finally {
    for (const unsubscribe of observers.values()) unsubscribe();
    if (owner) owner();
    client.unmount();
    client.clear();
    Date.now = priorNow;
  }
}

function experimentFixtures() {
  const cases = {...FIXTURES};
  for (let index = 0; index < 24; index++) {
    const duration = 65 + index;
    const starts = [[0, "first"], [index % 9 + 1, "second"], [(index * 7) % 31 + 1, "third"]];
    const ends = index % 3 === 0 ? [[52, "first"], [57, "second"], [61, "third"]] : [];
    const visibility = index % 2 === 0 ? [[20, false], [45, true]] : [];
    cases[`rotating-${String(index).padStart(2, "0")}`] = {
      starts, ends, visibility, duration, latency: (index * 3) % 18 + 1, background: index % 7 === 0,
    };
  }
  return cases;
}

const reports = {};
const strategy = process.argv[2];
if (!["individual", "shared"].includes(strategy)) throw new Error("choose a known polling strategy");
for (const [name, fixture] of Object.entries(experimentFixtures())) {
  const { samples, ...row } = await simulate(fixture, strategy);
  reports[name] = { ...row, sampled: samples.length,
    samples_sha256: createHash("sha256").update(JSON.stringify(samples)).digest("hex"),
    values_sha256: createHash("sha256").update(JSON.stringify(samples.map(([time, value]) => [time, value]))).digest("hex"),
  };
}
process.stdout.write(JSON.stringify(reports));
