"""Compare independent cache accounting with direct per-scope compositions."""

from collections import defaultdict
import hashlib
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cache_replay import replay_cache
from engine.data import as_json

SUITE = "partitioned-cache-scope-replay"
PROTOCOL = "rsi/partitioned-cache-protocol-v1.json"
HARNESS = "benchmarks/rsi_partitioned_cache.py"
COUNTS = ("origin_requests", "known_origin_bytes", "unknown_origin_responses", "expired_cached_entries",
          "discarded_cached_entries", "oversize_origin_responses", "admission_bypasses", "expired_by_write_age")


def fixtures(name):
    doc = dict(version=1, strategy="lru", capacity_unit="bytes", ttl_seconds=10, capacities=[2, 4],
               requests=[[1, 5, second, 2] for second in range(4)], scope_ids=[28, 42, 28, 42])
    if name == "isolated-churn":
        rows = [(1, 2), (2, 2), (3, 4), (4, 4), (1, 2), (2, 2), (5, 4), (6, 4), (1, 2), (2, 2)]
        doc.update(ttl_seconds=20, capacities=[4, 8], requests=[[key, 5, i, size] for i, (key, size) in enumerate(rows)],
                   scope_ids=[42 if size == 4 else 28 for _, size in rows])
    elif name == "cleanup":
        doc.update(ttl_seconds=3, capacities=[4, 8], requests=[[1, 5, 0, 4], [2, 5, 5, 4]],
                   scope_ids=[28, 42], residency_end_seconds=10)
    elif name in {"selective", "clear"}:
        doc["invalidations"] = [[2, 1 if name == "selective" else None]]
    elif name == "unknown":
        doc["requests"][1][1] = None
    elif name == "age":
        doc.update(ttl_basis="access", max_write_age_seconds=8)
        doc["requests"][-2][2], doc["requests"][-1][2] = 5, 6
    elif name == "single":
        doc.update(scope_ids=[28] * 4, invalidations=[[2, 1]], residency_end_seconds=20)
    elif name == "untimed-objects":
        del doc["ttl_seconds"]
        del doc["capacity_unit"]
        doc["requests"] = [row[:2] for row in doc["requests"]]
    elif name in {"scale", "too-many"}:
        limit = 64 if name == "scale" else 65
        doc.update(scope_ids=[i % limit for i in range(4096)],
                   requests=[[i % 5, 7, i, 2] for i in range(4096)], residency_end_seconds=5000)
    elif name == "length":
        doc["scope_ids"].pop()
    elif name == "bad-id":
        doc["scope_ids"][0] = True
    elif name == "seeded":
        random = Random(12090)
        for iteration in range(60):
            size = random.randrange(3, 25)
            trial = dict(doc, capacities=[0, 8, 20], ttl_seconds=random.randrange(1, 15),
                         requests=[[random.randrange(4), random.choice([4, None]), i // 2, random.randrange(1, 13)]
                                   for i in range(size)],
                         scope_ids=[random.randrange(3) for _ in range(size)], residency_end_seconds=size)
            if iteration % 2:
                trial.update(ttl_basis="access", max_write_age_seconds=random.randrange(1, 21))
            if iteration % 3:
                trial.update(invalidations=[[1, None], [2, 1]], max_object_bytes=random.randrange(1, 13))
            yield trial
        return
    yield doc


def composition(doc):
    groups = defaultdict(list)
    for index, scope in enumerate(doc["scope_ids"]):
        groups[scope].append(index)
    base = {key: value for key, value in doc.items() if key not in ("scope_ids", "invalidations")}
    runs = []
    for indices in groups.values():
        invalidations = [[indices.index(position), key] for position, key in doc.get("invalidations", []) if position in indices]
        run = replay_cache(dict(base, requests=[doc["requests"][i] for i in indices], invalidations=invalidations))
        runs.append(run["capacities"])
    results = []
    for rows in zip(*runs, strict=True):
        capacity = rows[0]["capacity"]
        row = dict(capacity_per_scope=capacity, total_capacity=capacity * len(groups))
        for field in COUNTS:
            if any(field in item for item in rows):
                row[field] = sum(item.get(field, 0) for item in rows)
        row["origin_bytes"] = None if row["unknown_origin_responses"] else row["known_origin_bytes"]
        if "peak_cached_bytes" in rows[0]:
            row["sum_of_scope_peaks_bytes"] = sum(item["peak_cached_bytes"] for item in rows)
        if "max_hit_age_seconds" in rows[0]:
            row["max_hit_age_seconds"] = max((item["max_hit_age_seconds"] for item in rows
                                              if item["max_hit_age_seconds"] is not None), default=None)
        if "residency" in rows[0]:
            row["residency"] = {kind: sum(item["residency"][kind] for item in rows) for kind in rows[0]["residency"]}
        results.append(row)
    return dict(scopes=len(groups), capacities=results)


def target(name, report, scoped):
    if name == "age":
        return [row["max_hit_age_seconds"] for row in (report["capacities"][1], scoped["capacities"][0])]
    before, after = report["capacities"][1], scoped["capacities"][0]
    origins = [before["origin_requests"], after["origin_requests"]]
    if name == "cleanup":
        return origins + [row["residency"][kind] for kind in ("request_cleanup_byte_seconds", "eager_expiry_byte_seconds")
                          for row in (before, after)]
    return origins


def measure(contract):
    results = {}
    for name in contract["scenarios"]:
        raw = hashlib.sha256()
        count, correct, error, observed = 0, True, None, None
        for doc in fixtures(name):
            base = replay_cache({key: value for key, value in doc.items() if key != "scope_ids"})
            raw.update(as_json(base).encode())
            count += 1
            try:
                result = replay_cache(doc)
            except ValueError as problem:
                error, correct = str(problem), False
                continue
            scoped = result.pop("scope_local", None)
            correct &= scoped == composition(doc) and result == base
            if name in contract["targets"]:
                observed = target(name, base, scoped)
        results[name] = dict(raw=raw.hexdigest(), fixtures=count, correct=correct, error=error, target=observed)
    return results


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["fixtures"] == (60 if key == "seeded" else 1)
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                    row["correct"] is True and row["target"] == contract["targets"].get(key))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
