"""Test a hard write-age bound on cache entries with idle expiry."""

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

SUITE = "cache-absolute-age-cap"
PROTOCOL = "rsi/cache-age-cap-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_age_cap.py"


def fixtures(name):
    times = [0, 3, 6, 9, 12]
    doc = dict(version=1, strategy="lru", ttl_seconds=5, ttl_basis="access", max_write_age_seconds=10,
               capacities=[2], requests=[[1, 10, time] for time in times])
    if name == "ordinary":
        doc.pop("max_write_age_seconds")
    elif name == "absolute-boundary":
        doc["requests"] = [[1, 10, time] for time in [0, 3, 6, 9, 10]]
    elif name == "order-matters":
        doc.update(ttl_seconds=8, requests=[[1, 10, 0], [2, 20, 3], [1, 10, 7], [3, 30, 10], [2, 20, 10]])
    elif name in {"coincidence", "idle-first"}:
        doc.update(max_write_age_seconds=5 if name == "coincidence" else 10, requests=[[1, 10, 0], [1, 10, 5]])
    elif name == "both-elapsed":
        doc.update(ttl_seconds=3, max_write_age_seconds=5, requests=[[1, 10, 0], [1, 10, 10]])
    elif name == "reset-by-invalidation":
        doc["invalidations"] = [[2, 1]]
    elif name == "weighted":
        doc.update(capacity_unit="bytes", capacities=[0, 7, 16], max_object_bytes=9,
                   requests=[[1, 10, 0, 8], [1, None, 3, 9], [2, 10, 7, 7], [1, 10, 10, 10], [2, 0, 12, 7]])
    elif name == "wrong-basis":
        doc["ttl_basis"] = "write"
    elif name == "invalid-age":
        doc["max_write_age_seconds"] = 0
    elif name == "seeded":
        random = Random(729)
        for i in range(80):
            byte_mode = bool(i % 2)
            rows = []
            for index in range(random.randint(4, 48)):
                row = [random.randrange(5), random.choice([0, 5, None]), index // 2]
                if byte_mode:
                    row.append(random.randint(1, 14))
                rows.append(row)
            case = dict(doc, capacities=[0, 5, 12], requests=rows, ttl_seconds=random.randrange(1, 9),
                        max_write_age_seconds=random.randrange(1, 16))
            if byte_mode:
                case.update(capacity_unit="bytes", max_object_bytes=random.randrange(15))
            if i % 3 == 0:
                case["invalidations"] = [[2, None], [3, 2]]
            yield case
        return
    yield doc


def oracle(doc, capacity):
    resident = []
    counters = Counter()
    oldest_hit = None
    byte_mode = doc.get("capacity_unit") == "bytes"
    events = {}
    for index, key in doc.get("invalidations", ()):
        events.setdefault(index, set()).add(key)
    for index, row in enumerate(doc["requests"]):
        key, origin, now = row[:3]
        footprint = row[-1] if byte_mode else 1
        valid = []
        for item in resident:
            deadline = item[1] + doc["max_write_age_seconds"]
            idle = item[2] + doc["ttl_seconds"]
            if now < min(deadline, idle):
                valid.append(item)
            else:
                counters["age" if deadline <= idle else "idle"] += 1
        targets = events.get(index, ())
        resident = [item for item in valid if item[0] not in targets and None not in targets]
        counters["discarded"] += len(valid) - len(resident)
        hit = next((slot for slot, item in enumerate(resident) if item[0] == key), None)
        if hit is not None:
            _, written, _, stored = resident.pop(hit)
            oldest_hit = max(oldest_hit or 0, now - written)
            resident.append((key, written, now, stored))
            continue
        counters["origin"] += 1
        counters["bytes"] += origin or 0
        counters["unknown"] += origin is None
        if footprint > capacity:
            counters["oversize"] += 1
        elif footprint > doc.get("max_object_bytes", footprint):
            counters["admission"] += 1
        else:
            resident.append((key, now, now, footprint))
            while sum(item[3] for item in resident) > capacity:
                resident.pop(0)
            counters["peak"] = max(counters["peak"], sum(item[3] for item in resident))
    report = dict(capacity=capacity, origin_requests=counters["origin"], known_origin_bytes=counters["bytes"],
                  origin_bytes=None if counters["unknown"] else counters["bytes"],
                  unknown_origin_responses=counters["unknown"],
                  expired_cached_entries=counters["age"] + counters["idle"], expired_by_write_age=counters["age"],
                  max_hit_age_seconds=oldest_hit)
    if doc.get("invalidations"):
        report["discarded_cached_entries"] = counters["discarded"]
    if byte_mode:
        report.update(oversize_origin_responses=counters["oversize"], peak_cached_bytes=counters["peak"])
    if "max_object_bytes" in doc:
        report["admission_bypasses"] = counters["admission"]
    return report


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        digest = hashlib.sha256()
        count, correct, error, target = 0, True, None, None
        for doc in fixtures(name):
            base = replay_cache({key: value for key, value in doc.items() if key != "max_write_age_seconds"})
            digest.update(as_json(base).encode())
            count += 1
            try:
                report = replay_cache(doc)
            except ValueError as problem:
                error, correct = str(problem), False
                continue
            if name == "ordinary":
                correct &= report == base
                continue
            correct &= report.get("max_write_age_seconds") == doc["max_write_age_seconds"]
            correct &= report["capacities"] == [oracle(doc, size) for size in doc["capacities"]]
            correct &= all(row["max_hit_age_seconds"] is None or row["max_hit_age_seconds"] < doc["max_write_age_seconds"]
                           for row in report["capacities"])
            if name in contract["targets"]:
                prior, observed = base["capacities"][0], report["capacities"][0]
                target = [prior["origin_requests"], observed["origin_requests"], observed["max_hit_age_seconds"],
                          observed["expired_by_write_age"]]
        rows[name] = dict(raw=digest.hexdigest(), correct=correct, error=error, target=target, fixtures=count)
    return rows


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["fixtures"] == (80 if key == "seeded" else 1)
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                    row["correct"] is True and row["target"] == contract["targets"].get(key))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
