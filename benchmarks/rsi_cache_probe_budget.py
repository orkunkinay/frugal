"""Measure a bounded budget for optional version probes against full reloads."""

from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.cache_version_refresh import VersionVerifiedCache
from benchmarks.frozen import run
from benchmarks.rsi_cache_version_refresh import ExpiringCache, TTL, replay
from engine.data import as_json

SUITE = "bounded-cache-probe-exploration"
PROTOCOL = "rsi/cache-probe-budget-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_probe_budget.py"
INPUTS = ("benchmarks/fixtures/cache_version_refresh.py", "benchmarks/rsi_cache_version_refresh.py")
WINDOW = 12
QUALITY = ("output", "stale", "worst_stale_seconds", "requests", "denied", "missing", "invalidations", "publishes", "notices")


def trace_for(name):
    items = [(0, "publish", "one", 1)]
    if name in {"churn", "mispriced", "conservative", "recover"}:
        stop = 16 if name == "recover" else 31
        items += [(now, "publish", "one", now // 3 + 1) for now in range(3, stop, 3)]
    return sorted(items + [(now, "read", "one", True) for now in range(31)], key=lambda item: item[0])


def settings(name):
    config = dict(body_cost=10, probe_cost=1, body_floor=10, probe_cap=1, reserve=2)
    if name == "expensive":
        config.update(probe_cost=12, probe_cap=12)
    elif name == "no-reserve":
        config["reserve"] = 0
    elif name == "free-probe":
        config.update(probe_cost=0, probe_cap=0, reserve=0)
    elif name == "mispriced":
        config["probe_cost"] = 4
    elif name == "conservative":
        config.update(body_floor=7, probe_cap=2)
    return config


def observed(trace, config, cache_factory, budget_cls=None):
    work = defaultdict(lambda: [0, 0])

    class ObservedCache:
        def __init__(self):
            self.cache = cache_factory()
            self.budget = (budget_cls(config["reserve"], config["probe_cap"], config["body_floor"])
                           if budget_cls else None)

        def notify(self, key, version):
            return self.cache.notify(key, version)

        def read(self, key, at, read_body, read_version):
            window = at // WINDOW

            def full(key):
                work[window][0] += 1
                return read_body(key)

            def probe(key):
                work[window][1] += 1
                return read_version(key)

            def version(key):
                if self.budget is None:
                    return probe(key)
                cached = self.cache.entries[key].version
                return self.budget.observe(window, cached, lambda: probe(key))

            return self.cache.read(key, at, full, version)

    counters = replay(trace, {}, ObservedCache, "exploration")
    observed_work = [[window, *counts] for window, counts in sorted(work.items())]
    if any(sum(row[i] for row in observed_work) != counters[key]
           for i, key in ((1, "full"), (2, "probes"))):
        raise ValueError("captured operation totals disagree")
    return counters, observed_work


def pair(before, other, costs):
    u, u_work = before
    v, v_work = other
    body, probe = costs["body_cost"], costs["probe_cost"]
    windows = defaultdict(int)
    for sign, rows in ((-1, u_work), (1, v_work)):
        for window, full, ver in rows:
            windows[window] += sign * (body * full + probe * ver)
    return dict(quality=all(v[key] == u[key] for key in QUALITY),
                operation_counts=[v["full"], v["probes"]], cost_delta=sum(windows.values()),
                worst_window_delta=max(windows.values(), default=0),
                windows=[[window, delta] for window, delta in sorted(windows.items())])


def work(trace, config, budget_cls):
    control = observed(trace, config, ExpiringCache)
    always = observed(trace, config, lambda: VersionVerifiedCache(TTL))
    result = dict(workload=sha256(as_json(trace).encode()).hexdigest(), baseline=control,
                  always=pair(control, always, config), budgeted=None)
    if budget_cls:
        budgeted = observed(trace, config, lambda: VersionVerifiedCache(TTL), budget_cls)
        result["budgeted"] = pair(control, budgeted, config)
    return result


def seeded(n, budget_cls):
    random = Random(10214)
    controls, qualified, improved, gained = [], 0, 0, 0
    for _ in range(n):
        config = dict(body_cost=random.randrange(1, 21), probe_cost=random.randrange(6),
                      reserve=random.randrange(8))
        config.update(body_floor=max(0, config["body_cost"] - random.randrange(3)),
                      probe_cap=config["probe_cost"] + random.randrange(3))
        trace = [(0, "publish", str(key), 1) for key in range(4)]
        revisions = [1] * 4
        for tick in range(1, 70):
            key = random.randrange(4)
            if random.randrange(5) == 0:
                revisions[key] += 1
                trace.append((tick, "publish", str(key), revisions[key]))
                if random.randrange(2):
                    trace.append((tick, "notify", str(key), revisions[key]))
            trace.append((tick, "read", str(key), random.randrange(9) != 0))
        row = work(trace, config, budget_cls)
        controls.append([row["workload"], row["baseline"], row["always"]])
        if budget_cls:
            after = row["budgeted"]
            qualified += after["quality"] and after["worst_window_delta"] <= config["reserve"]
            improved += after["cost_delta"] < row["always"]["cost_delta"]
            gained += after["cost_delta"] < 0
    return dict(cases=n, control=sha256(as_json(controls).encode()).hexdigest(),
                qualified=qualified if budget_cls else None, beat_always=improved if budget_cls else None,
                saved=gained if budget_cls else None)


def measure(contract):
    try:
        from benchmarks.fixtures.cache_probe_budget import ProbeBudget
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.cache_probe_budget":
            raise
        ProbeBudget = None
    rows = {name: work(trace_for(name), settings(name), ProbeBudget)
            for name in contract["scenarios"] if name != "seeded"}
    for row in rows.values():
        row["baseline"] = sha256(as_json(row["baseline"]).encode()).hexdigest()
    rows["seeded"] = seeded(contract["trials"], ProbeBudget)
    return rows


def compare(rows, baseline, contract):
    for name, target in contract["outcomes"].items():
        row, old = rows[name], baseline[name]
        after = row["budgeted"]
        if (old["budgeted"] is not None or after is None or after["quality"] is not True
                or any(row[key] != old[key] for key in ("workload", "baseline", "always"))
                or [after["operation_counts"], after["cost_delta"], after["worst_window_delta"]] != target):
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (row["control"] == old["control"] and row["cases"] == row["qualified"] == contract["trials"]
            and row["beat_always"] >= contract["beat_always"] and row["saved"] >= contract["min_saved"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
