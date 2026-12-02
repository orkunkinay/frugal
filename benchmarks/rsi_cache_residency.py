"""Compare modeled retention when expired cache entries are removed at different times."""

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

SUITE = "timed-cache-residency-accounting"
PROTOCOL = "rsi/timed-cache-residency-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_residency.py"


def fixtures(name):
    doc = dict(version=1, strategy="lru", capacity_unit="bytes", ttl_seconds=3, capacities=[10],
               requests=[[1, 10, 0, 10], [2, 10, 10, 5]], residency_end_seconds=12)
    if name == "ordinary":
        doc.pop("residency_end_seconds")
    elif name in {"idle-renewal", "hard-age"}:
        doc.update(ttl_basis="access", ttl_seconds=5, residency_end_seconds=14,
                   requests=[[1, 10, second, 10] for second in (0, 3, 7)])
        if name == "hard-age":
            doc["max_write_age_seconds"] = 9
    elif name == "same-time":
        doc.update(capacities=[5], residency_end_seconds=2, requests=[[1, 10, 0, 5], [2, 5, 0, 5]])
    elif name == "invalidations":
        doc.update(ttl_seconds=10, invalidations=[[2, 1], [4, None]], residency_end_seconds=8,
                   requests=[[key, 10, second, 3] for key, second in [(1, 0), (2, 1), (1, 3), (2, 4), (2, 5)]])
    elif name == "unknown-origin":
        doc["requests"][0][1] = None
    elif name == "bypassed":
        doc["max_object_bytes"] = 4
    elif name == "huge-horizon":
        doc.update(requests=[[1, 2, 0, 5]], residency_end_seconds=10**12)
    elif name == "fitting-capacities":
        doc["capacities"] = [15, 20]
    elif name == "missing-timing":
        doc.pop("ttl_seconds")
        doc["requests"] = [[key, size, footprint] for key, size, _, footprint in doc["requests"]]
    elif name == "object-capacity":
        doc.pop("capacity_unit")
        doc["requests"] = [row[:3] for row in doc["requests"]]
    elif name == "early-end":
        doc["residency_end_seconds"] = 9
    elif name == "seeded":
        random = Random(8106)
        for index in range(60):
            trace = [[random.randrange(6), random.choice([0, 7, None]), tick // 2, random.randrange(1, 14)]
                     for tick in range(random.randrange(4, 42))]
            trial = dict(doc, capacities=[0, 6, 30], ttl_seconds=random.randrange(1, 9), requests=trace,
                         residency_end_seconds=trace[-1][2] + random.randrange(8))
            if index % 2:
                trial["ttl_basis"] = "access"
            if index % 4 == 3:
                trial["max_write_age_seconds"] = random.randrange(1, 15)
            if index % 3 == 0:
                trial.update(max_object_bytes=random.randrange(1, 15), invalidations=[[1, None], [2, 1]])
            yield trial
        return
    yield doc


def area(doc, capacity, *, eager):
    requests = defaultdict(list)
    for index, row in enumerate(doc["requests"]):
        requests[row[2]].append((index, row))
    invalidations = defaultdict(set)
    for index, key in doc.get("invalidations", []):
        invalidations[index].add(key)
    seconds = doc["ttl_seconds"]
    age = doc.get("max_write_age_seconds")
    uses = doc.get("ttl_basis") == "access"
    recent = []
    total = 0
    for now in range(doc["residency_end_seconds"]):
        if eager or now in requests:
            recent = [row for row in recent if now - row[2] < seconds and (age is None or now - row[1] < age)]
        for index, (key, _, _, footprint) in requests.get(now, []):
            targets = invalidations[index]
            recent = [entry for entry in recent if entry[0] not in targets and None not in targets]
            hit = next((i for i, row in enumerate(recent) if row[0] == key), None)
            if hit is not None:
                _, written, last, stored = recent.pop(hit)
                recent.append((key, written, now if uses else last, stored))
            elif footprint <= min(capacity, doc.get("max_object_bytes", footprint)):
                recent.append((key, now, now, footprint))
                while sum(item[3] for item in recent) > capacity:
                    recent.pop(0)
        total += sum(row[3] for row in recent)
    return total


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        digest = hashlib.sha256()
        count, correct, error, target = 0, True, None, None
        for doc in fixtures(name):
            before = replay_cache({key: value for key, value in doc.items() if key != "residency_end_seconds"})
            digest.update(as_json(before).encode())
            count += 1
            try:
                report = replay_cache(doc)
            except ValueError as problem:
                error, correct = str(problem), False
                continue
            if name == "ordinary":
                correct &= report == before
                continue
            correct &= report.pop("residency_end_seconds", None) == doc["residency_end_seconds"]
            if name == "fitting-capacities":
                first, other = [row["residency"] for row in report["capacities"]]
                saved = first["eager_expiry_byte_seconds"]
                first["eager_expiry_byte_seconds"] = -1
                correct &= other["eager_expiry_byte_seconds"] >= 0
                first["eager_expiry_byte_seconds"] = saved
            for row in report["capacities"]:
                data = row.pop("residency", {})
                values = [data.get("eager_expiry_byte_seconds"), data.get("request_cleanup_byte_seconds")]
                reference = ([15, 5 * (10**12)] if name == "huge-horizon" else
                             [area(doc, row["capacity"], eager=True), area(doc, row["capacity"], eager=False)])
                correct &= values == reference
                if name in contract["targets"]:
                    target = values
            correct &= before == report
        rows[name] = dict(raw=digest.hexdigest(), correct=correct, error=error, target=target, fixtures=count)
    return rows


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["fixtures"] == (60 if key == "seeded" else 1)
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                    row["correct"] is True and row["target"] == contract["targets"].get(key))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
