"""Compare expiry reloads with authoritative version checks after the same deadline."""

from decimal import Decimal
from hashlib import sha256
from operator import itemgetter
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json

SUITE = "bounded-cache-version-refresh"
PROTOCOL = "rsi/cache-version-refresh-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_version_refresh.py"
TTL = 3


class ExpiringCache:
    """Control that reloads the representation at expiry."""

    def __init__(self):
        self.entries = {}

    def notify(self, key, version):
        if key in self.entries and self.entries[key][0] < version:
            del self.entries[key]
            return True
        return False

    def read(self, key, elapsed, full, version):
        if key in self.entries and elapsed < self.entries[key][2]:
            return self.entries[key][0], self.entries[key][1]
        revision, body = full(key)
        self.entries[key] = revision, body, elapsed + TTL
        return revision, body


def fixture(name):
    writes = [(0, "publish", "a", 1)]
    events = []
    requests = [(t, "read", "a", True) for t in range(16)]
    faults = {}
    if name == "churn":
        writes += [(t, "publish", "a", 1 + t // 3) for t in range(3, 16, 3)]
    elif name == "cold":
        writes = [(0, "publish", str(t), 1) for t in range(6)]
        requests = [(t, "read", str(t), True) for t in range(6)]
    elif name == "late-duplicate":
        writes += [(1, "publish", "a", 2), (4, "publish", "a", 3)]
        events = [(1, "notify", "a", 2), (2, "notify", "a", 1), (3, "notify", "a", 2)]
        requests = requests[:8]
    elif name in ("missing-notification", "weak-authority"):
        writes += [(1, "publish", "a", 2), (2, "publish", "a", 3)]
        requests = requests[:7]
        if name == "weak-authority":
            faults = {3: 1}
    elif name == "timeout":
        requests = requests[:10]
        faults = {3: None}
    elif name == "permission":
        requests = [(0, "read", "a", True), (3, "read", "a", False), (4, "read", "a", True)]
    elif name == "deletion":
        writes += [(3, "publish", "a", 2)]
        requests = requests[:7]
    return sorted(writes + events + requests, key=itemgetter(0)), faults


def replay(trace, faults, factory, name):
    live, first_changed, responses, active = {}, {}, [], factory()
    current_time = 0
    counts = dict(full=0, body_bytes=0, probes=0, publishes=0, notices=0, invalidations=0,
                  stale=0, worst_stale_seconds=0, denied=0, missing=0)

    def full(key):
        revision, body = live[key]
        counts["full"] += 1
        counts["body_bytes"] += len(body or b"")
        return revision, body

    def probe(key):
        counts["probes"] += 1
        return faults.get(current_time, live[key][0])

    for current_time, action, key, value in trace:
        if action == "publish":
            body = None if name == "deletion" and value == 2 else bytes([value]) * (1024 + value)
            live[key] = value, body
            first_changed[key, value] = current_time
            counts["publishes"] += 1
        elif action == "notify":
            counts["notices"] += 1
            counts["invalidations"] += active.notify(key, value)
        elif not value:
            responses.append([403, None])
            counts["denied"] += 1
        else:
            served, body = active.read(key, current_time, full, probe)
            latest, _ = live[key]
            if served != latest:
                counts["stale"] += 1
                lag = current_time - first_changed[key, served + 1]
                counts["worst_stale_seconds"] = max(counts["worst_stale_seconds"], lag)
            counts["missing"] += body is None
            responses.append([404 if body is None else 200, sha256(body).hexdigest() if body is not None else None])
    probe_price = Decimal("1.25" if name == "expensive-probes" else ".10")
    total = Decimal(counts["full"]) + probe_price * counts["probes"]
    total += Decimal(".20") * counts["publishes"] + Decimal(".05") * counts["notices"]
    return dict(**counts, requests=len(responses), modeled_cost=str(total),
                output=sha256(as_json(responses).encode()).hexdigest())


def trial(name, factory):
    trace, faults = fixture(name)
    return dict(baseline=replay(trace, faults, ExpiringCache, name),
                candidate=replay(trace, faults, factory, name) if factory else None,
                workload=sha256(as_json(dict(trace=trace, faults=faults)).encode()).hexdigest())


def seeded(cases, factory):
    random = Random(1811)
    outputs, saved, trials = 0, 0, []
    for _ in range(cases):
        trace = [(0, "publish", str(n), 1) for n in range(4)]
        revisions = dict.fromkeys((str(n) for n in range(4)), 1)
        for tick in range(1, 40):
            key = random.choice(list(revisions))
            if random.randrange(5) == 0:
                revisions[key] += 1
                trace.append((tick, "publish", key, revisions[key]))
                if random.randrange(2):
                    trace.append((tick, "notify", key, revisions[key]))
            trace.append((tick, "read", key, random.randrange(9) != 0))
        baseline = replay(trace, {}, ExpiringCache, "generated")
        trials.append(baseline["output"])
        if factory is not None:
            after = replay(trace, {}, factory, "generated")
            parity = all(after[key] == baseline[key] for key in
                         ("output", "stale", "worst_stale_seconds", "requests", "denied", "missing", "invalidations"))
            outputs += parity and after["full"] <= baseline["full"]
            saved += after["full"] < baseline["full"]
    return dict(cases=cases, baseline=sha256(as_json(trials).encode()).hexdigest(),
                matched=outputs if factory is not None else None, improved=saved if factory is not None else None)


def measure(contract):
    try:
        from benchmarks.fixtures.cache_version_refresh import VersionVerifiedCache
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.cache_version_refresh":
            raise
        factory = None
    else:
        def factory():
            return VersionVerifiedCache(TTL)
    rows = {name: trial(name, factory) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = seeded(contract["trials"], factory)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["scenarios_outcome"].items():
        row, old = rows[name], baseline[name]
        before, after = row["baseline"], row["candidate"]
        if (old["candidate"] is not None or row["workload"] != old["workload"]
                or before != old["baseline"] or after is None):
            return False
        fields = ("full", "probes", "stale", "worst_stale_seconds", "modeled_cost")
        if ([before["full"], *(after[key] for key in fields), before["output"] == after["output"]] != expected
                or not all(after[key] == before[key] for key in
                           ("publishes", "notices", "invalidations", "requests", "denied", "missing"))):
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (old["matched"] is None and row["cases"] == row["matched"] == contract["trials"]
            and row["baseline"] == old["baseline"] and row["improved"] >= contract["minimum_improvements"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
