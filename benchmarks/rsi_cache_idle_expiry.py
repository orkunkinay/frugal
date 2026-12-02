"""Compare a cache's idle expiry with write expiry and track the age of hits."""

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

SUITE = "cache-idle-expiry-replay"
PROTOCOL = "rsi/cache-idle-expiry-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_idle_expiry.py"


def fixtures(name):
    durations = [0, 3, 6, 9, 12]
    if name == "exact-boundary":
        durations = [0, 4, 9]
    elif name == "same-time-hits":
        durations = [0, 0, 0]
    rows = [[1, 10, tick] for tick in durations]
    document = dict(version=1, strategy="lru", capacities=[2], requests=rows, ttl_seconds=5, ttl_basis="access")
    if name == "ordinary":
        document.pop("ttl_basis")
    elif name == "explicit-write":
        document["ttl_basis"] = "write"
    elif name == "reset-by-invalidation":
        document["invalidations"] = [[2, 1]]
    elif name == "no-hits":
        document["requests"] = [[1, 10, 0], [2, 20, 1], [3, None, 2]]
    elif name in {"byte-weighted", "admission"}:
        document.update(capacity_unit="bytes", capacities=[0, 6, 10])
        document["requests"] = [[1, 10, 0, 4], [1, 12, 4, 10], [2, 20, 6, 6], [1, 10, 7, 4], [2, 20, 11, 6]]
        if name == "admission":
            document["max_object_bytes"] = 4
    elif name == "missing-ttl":
        document.pop("ttl_seconds")
        document["requests"] = [row[:2] for row in rows]
    elif name == "invalid-basis":
        document["ttl_basis"] = "read-or-write"
    elif name == "seeded":
        random = Random(82016)
        for i in range(80):
            case = dict(document, capacities=[0, 4, 9], ttl_seconds=random.randint(1, 9), requests=[])
            if i % 2:
                case["capacity_unit"] = "bytes"
            if i % 4 == 3:
                case["max_object_bytes"] = random.randint(0, 9)
            for index in range(random.randint(4, 44)):
                row = [random.randrange(5), random.choice([0, None, 7, 9]), index // 2]
                if i % 2:
                    row.append(random.randint(1, 10))
                case["requests"].append(row)
            if i % 3 == 1:
                case["invalidations"] = [[2, None], [3, random.randrange(5)]]
            yield case
        return
    yield document


def oracle(doc, capacity):
    resident = []
    counts = Counter()
    age = None
    weighted = doc.get("capacity_unit") == "bytes"
    ttl = doc["ttl_seconds"]
    events = {}
    for index, key in doc.get("invalidations", []):
        events.setdefault(index, set()).add(key)
    for index, row in enumerate(doc["requests"]):
        key, origin, now = row[:3]
        size = row[3] if weighted else 1
        active = [entry for entry in resident if now - entry[2] < ttl]
        counts["expired"] += len(resident) - len(active)
        targets = events.get(index, ())
        resident = [entry for entry in active if None not in targets and entry[0] not in targets]
        counts["discarded"] += len(active) - len(resident)
        found = next((pos for pos, entry in enumerate(resident) if entry[0] == key), None)
        if found is not None:
            _, written, _, footprint = resident.pop(found)
            age = max(age or 0, now - written)
            resident.append((key, written, now, footprint))
            continue
        counts["misses"] += 1
        counts["known"] += origin or 0
        counts["unknown"] += origin is None
        if size > capacity:
            counts["oversized"] += 1
        elif size > doc.get("max_object_bytes", size):
            counts["bypass"] += 1
        else:
            resident.append((key, now, now, size))
            while sum(entry[3] for entry in resident) > capacity:
                resident.pop(0)
            counts["peak"] = max(counts["peak"], sum(entry[3] for entry in resident))
    result = dict(capacity=capacity, origin_requests=counts["misses"], known_origin_bytes=counts["known"],
                  origin_bytes=None if counts["unknown"] else counts["known"], unknown_origin_responses=counts["unknown"],
                  expired_cached_entries=counts["expired"], max_hit_age_seconds=age)
    if events:
        result["discarded_cached_entries"] = counts["discarded"]
    if weighted:
        result.update(oversize_origin_responses=counts["oversized"], peak_cached_bytes=counts["peak"])
    if "max_object_bytes" in doc:
        result["admission_bypasses"] = counts["bypass"]
    return result


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        digest = hashlib.sha256()
        correct, count = True, 0
        error = observed = None
        for doc in fixtures(name):
            base = replay_cache({key: value for key, value in doc.items() if key != "ttl_basis"})
            digest.update(as_json(base).encode())
            count += 1
            try:
                actual = replay_cache(doc)
            except ValueError as problem:
                correct, error = False, str(problem)
                continue
            if name in {"ordinary", "explicit-write"}:
                correct &= actual == (base if name == "ordinary" else dict(base, ttl_basis="write"))
                continue
            correct &= actual.get("ttl_basis") == "access"
            correct &= actual["capacities"] == [oracle(doc, size) for size in doc["capacities"]]
            if name in contract["targets"]:
                before, after = base["capacities"][0], actual["capacities"][0]
                observed = [before["origin_requests"], after["origin_requests"], after["max_hit_age_seconds"]]
        rows[name] = dict(raw=digest.hexdigest(), correct=correct, error=error, target=observed, fixtures=count)
    return rows


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["fixtures"] == (80 if key == "seeded" else 1)
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                    row["correct"] is True and row["target"] == contract["targets"].get(key))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
