"""Compare byte-limited LRU occupancy with a separate list-based replay."""

import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cache_replay import replay_cache
from engine.data import as_json

SUITE = "byte-capacity-cache-replay"
PROTOCOL = "rsi/byte-cache-protocol-v1.json"
HARNESS = "benchmarks/rsi_byte_cache.py"


def fixture(name):
    capacities = [0, 5, 7]
    requests = [[1, 100, 4], [2, 200, 3], [1, 110, 4]]
    result = dict(version=1, strategy="lru", capacity_unit="bytes")
    if name == "ordinary":
        requests = [[key, origin] for key, origin, _ in requests]
        del result["capacity_unit"]
    elif name == "bypass-reversal":
        capacities = [6, 10]
        requests = [[key, 120, 10 if key == 3 else 3] for key in [1, 2, 3, 1, 2, 3, 1, 2]]
    elif name == "footprint-change":
        capacities = [6]
        requests = [[1, 1, 2], [1, 1, 100], [2, 2, 4], [1, 1, 2]]
    elif name == "expiry-frees":
        capacities = [10]
        requests = [[1, 10, 0, 6], [2, 20, 3, 4], [1, 10, 4, 6], [3, 30, 5, 6], [2, 20, 6, 4]]
        result["ttl_seconds"] = 5
    elif name == "cleanup-events":
        capacities = [8, 10]
        requests = [[key, 100 + index, index, 3 + key] for index, key in enumerate([1, 2, 1, 3, 2, 1, 3, 2])]
        result.update(ttl_seconds=3, invalidations=[[3, 1], [4, 2], [6, None]])
    elif name == "unknown-origin":
        requests = [[1, None, 3], [2, 20, 2], [1, 0, 3], [2, None, 2]]
    elif name == "bounded":
        capacities = [0, 9, 48]
        requests = [[index % 21, index % 31, index // 11, 1 + index % 13] for index in range(20_000)]
        result.update(ttl_seconds=11, invalidations=[[i * 193, (i * 17) % 21] for i in range(100)])
    elif name == "bad-unit":
        result["capacity_unit"] = "kb"
    elif name == "bad-capacity":
        capacities[-1] = 10**15 + 1
    elif name == "missing-weight":
        requests[0].pop()
    elif name == "unknown-weight":
        requests[0][-1] = None
    return dict(result, capacities=capacities, requests=requests)


def oracle(document, capacity):
    resident = []
    ttl = document.get("ttl_seconds")
    missed = known = unknown = discarded = expired = bypass = peak = 0
    for index, row in enumerate(document["requests"]):
        key, origin, footprint = row[0], row[1], row[-1]
        when = row[2] if ttl is not None else 0
        if ttl is not None:
            fresh = [entry for entry in resident if when - entry[1] < ttl]
            expired += len(resident) - len(fresh)
            resident = fresh
        invalid = {target for number, target in document.get("invalidations", []) if number == index}
        fresh = [entry for entry in resident if entry[0] not in invalid and None not in invalid]
        discarded += len(resident) - len(fresh)
        resident = fresh
        hits = [i for i, entry in enumerate(resident) if entry[0] == key]
        if hits:
            resident.append(resident.pop(hits[0]))
            continue
        missed += 1
        known += origin or 0
        unknown += origin is None
        if footprint > capacity:
            bypass += 1
            continue
        while sum(entry[2] for entry in resident) + footprint > capacity:
            resident.pop(0)
        resident.append((key, when, footprint))
        peak = max(peak, sum(entry[2] for entry in resident))
    result = dict(capacity=capacity, origin_requests=missed, origin_bytes=None if unknown else known,
                  known_origin_bytes=known, unknown_origin_responses=unknown, oversize_origin_responses=bypass,
                  peak_cached_bytes=peak)
    if ttl is not None:
        result["expired_cached_entries"] = expired
    if document.get("invalidations"):
        result["discarded_cached_entries"] = discarded
    return result


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        doc = fixture(name)
        try:
            report = replay_cache(doc)
        except ValueError as problem:
            rows[name] = dict(error=str(problem), digest=None, correct=False, origins=None)
            continue
        correct = (name == "ordinary" or report.get("capacity_unit") == "bytes"
                   and report["capacities"] == [oracle(doc, size) for size in doc["capacities"]])
        rows[name] = dict(error=None, digest=hashlib.sha256(as_json(report).encode()).hexdigest(),
                          correct=correct, origins=[row["origin_requests"] for row in report["capacities"]])
    return rows


def compare(rows, baseline, contract):
    return all(row["error"] == contract["errors"][key] if key in contract["errors"] else row["correct"] is True
               and (key != "ordinary" or row["digest"] == baseline[key]["digest"])
               and (key not in contract["origin_targets"] or row["origins"] == contract["origin_targets"][key])
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
