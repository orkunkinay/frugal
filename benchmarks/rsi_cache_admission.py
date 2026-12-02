"""Check an explicit maximum object size without changing the cache budget."""

from collections import Counter
import hashlib
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cache_replay import replay_cache
from engine.data import as_json

SUITE = "weighted-cache-object-admission"
PROTOCOL = "rsi/cache-admission-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_admission.py"


def fixtures(name):
    sizes = [10]
    rows = [[key, 10, 10 if key == 3 else 3] for key in [1, 2, 3, 1, 2, 3, 1, 2]]
    limit = 6
    options = {}
    if name == "large-hot":
        rows = [[3, 1000, 10] for _ in range(12)]
    elif name == "more-bytes":
        rows = [[key, 1000 if key == 3 else 1, 10 if key == 3 else 3] for key in [1, 2, 3, 3, 1, 2]]
    elif name == "physical-cap":
        sizes = [0, 3, 6, 10]
    elif name == "expiry-and-invalidation":
        rows = [[key, size, tick, footprint] for tick, (key, size, footprint) in enumerate(rows)]
        options.update(ttl_seconds=3, invalidations=[[2, 1], [4, None], [7, 2]])
    elif name == "footprint-on-hit":
        rows = [[1, 10, 4], [1, 20, 8], [2, 30, 6], [1, 20, 8]]
    elif name == "unknown-origin":
        rows[2][1] = None
    elif name == "zero-limit":
        limit = 0
    elif name == "invalid-limit":
        limit = True
    elif name == "seeded":
        random = Random(82495)
        for _ in range(60):
            timed = bool(random.getrandbits(1))
            trace = []
            for index in range(random.randint(1, 58)):
                row = [random.randrange(8), random.choice([0, 8, 30, None])]
                if timed:
                    row.append(index // 2)
                row.append(random.randrange(1, 15))
                trace.append(row)
            result = dict(version=1, strategy="lru", capacity_unit="bytes", capacities=[0, 6, 20],
                          requests=trace, max_object_bytes=random.randrange(15))
            if timed:
                result["ttl_seconds"] = random.randrange(1, 17)
            yield result
        return
    document = dict(version=1, strategy="lru", capacity_unit="bytes", capacities=sizes, requests=rows, **options)
    if name != "ordinary":
        document["max_object_bytes"] = limit
    if name == "object-mode":
        document.pop("capacity_unit")
        document["requests"] = [row[:2] for row in rows]
    yield document


def oracle(document, capacity):
    ttl = document.get("ttl_seconds")
    cutoff = document["max_object_bytes"]
    store = []
    counts = Counter()
    peak = 0
    events = {}
    for when, key in document.get("invalidations", ()):
        events.setdefault(when, set()).add(key)
    for index, row in enumerate(document["requests"]):
        key, amount, footprint = row[0], row[1], row[-1]
        now = row[2] if ttl else 0
        fresh = [obj for obj in store if not ttl or now - obj[1] < ttl]
        counts["expire"] += len(store) - len(fresh)
        cases = events.get(index, ())
        store = [obj for obj in fresh if None not in cases and obj[0] not in cases]
        counts["discard"] += len(fresh) - len(store)
        position = next((offset for offset, item in enumerate(store) if item[0] == key), None)
        if position is not None:
            store.append(store.pop(position))
            continue
        counts["miss"] += 1
        counts["bytes"] += amount or 0
        counts["unknown"] += amount is None
        if footprint > capacity:
            counts["oversize"] += 1
        elif footprint > cutoff:
            counts["admission"] += 1
        else:
            store.append((key, now, footprint))
            while sum(item[2] for item in store) > capacity:
                del store[0]
            peak = max(peak, sum(item[2] for item in store))
    result = dict(capacity=capacity, origin_requests=counts["miss"], origin_bytes=None if counts["unknown"] else counts["bytes"],
                  known_origin_bytes=counts["bytes"], unknown_origin_responses=counts["unknown"], peak_cached_bytes=peak,
                  oversize_origin_responses=counts["oversize"], admission_bypasses=counts["admission"])
    if ttl:
        result["expired_cached_entries"] = counts["expire"]
    if events:
        result["discarded_cached_entries"] = counts["discard"]
    return result


def measure(contract):
    results = {}
    for name in contract["scenarios"]:
        digest = hashlib.sha256()
        count = 0
        correct = True
        error = target = None
        for document in fixtures(name):
            baseline = replay_cache({key: value for key, value in document.items() if key != "max_object_bytes"})
            digest.update(as_json(baseline).encode())
            count += 1
            try:
                actual = replay_cache(document)
            except ValueError as problem:
                error = str(problem)
                correct = False
                continue
            if name == "ordinary":
                correct &= actual == baseline
            else:
                correct &= actual.get("max_object_bytes") == document["max_object_bytes"]
                correct &= actual["capacities"] == [oracle(document, size) for size in document["capacities"]]
                if name in contract["targets"]:
                    before, after = baseline["capacities"][0], actual["capacities"][0]
                    target = dict(base_reads=before["origin_requests"], reads=after["origin_requests"],
                                  base_bytes=before["origin_bytes"], bytes=after["origin_bytes"])
        results[name] = dict(raw=digest.hexdigest(), correct=correct, error=error, fixtures=count, target=target)
    return results


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["fixtures"] == (60 if key == "seeded" else 1)
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                    row["correct"] is True and row["target"] == contract["targets"].get(key))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
