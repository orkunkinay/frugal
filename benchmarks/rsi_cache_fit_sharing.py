"""Count replay passes across capacities that can hold the entire working set."""

import hashlib
from pathlib import Path
import sys
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine import cache_replay
from engine.data import as_json

SUITE = "reuse-full-footprint-cache-capacities"
PROTOCOL = "rsi/cache-fit-sharing-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_fit_sharing.py"


def fixture(name):
    rows = [[index % 4, None if index % 7 == 0 else index + 1] for index in range(28)]
    doc = dict(version=1, strategy="lru", capacities=[0, 1, 3, *range(4, 17)], requests=rows)
    if name == "single":
        doc["capacities"] = [5]
    elif name in {"timed", "idle", "hard-age"}:
        doc.update(ttl_seconds=3, requests=[[*row, index // 2] for index, row in enumerate(rows)],
                   invalidations=[[6, 2], [11, None]], capacities=[4, 5, 6])
        if name != "timed":
            doc["ttl_basis"] = "access"
        if name == "hard-age":
            doc["max_write_age_seconds"] = 8
    elif name == "weighted":
        doc.update(capacity_unit="bytes", capacities=[8, 10, 16, 17, 18],
                   requests=[[1, 10, 5], [2, 4, 4], [1, None, 12], [1, 24, 5], [2, 4, 4]],
                   invalidations=[[2, 1]])
    elif name in {"admission-classification", "all-bypass"}:
        doc.update(capacity_unit="bytes", max_object_bytes=4 if name == "admission-classification" else 0,
                   capacities=[6, 8, 10, 12] if name == "admission-classification" else [8, 10, 12],
                   requests=[[1, 12, 3], [2, 12, 3], [3, 120, 10], [1, 12, 3], [3, 120, 10]])
    elif name == "no-proof":
        doc.update(capacity_unit="bytes", capacities=[4, 6, 8], requests=[[*row, 2 + row[0]] for row in rows])
    elif name == "invalid":
        doc["capacities"] = [1, 2, 2]
    elif name == "limit-sized":
        doc.update(capacities=list(range(32, 48)), ttl_seconds=10, ttl_basis="access", max_write_age_seconds=80,
                   requests=[[index % 32, index % 512, index // 20] for index in range(20_000)])
    return doc


def evaluate(name):
    document = fixture(name)
    started = perf_counter_ns()
    with (patch.object(cache_replay, "replay_capacity", wraps=cache_replay.replay_capacity) as ordinary,
          patch.object(cache_replay, "replay_timed_capacity", wraps=cache_replay.replay_timed_capacity) as timed,
          patch.object(cache_replay, "replay_weighted_capacity", wraps=cache_replay.replay_weighted_capacity) as sized):
        try:
            result = cache_replay.replay_cache(document)
        except ValueError as error:
            result = {"error": str(error)}
    elapsed_us = round((perf_counter_ns() - started) / 1000)
    calls = ordinary.call_count + timed.call_count + sized.call_count
    digest = hashlib.sha256(as_json(result).encode()).hexdigest()
    reports = result.get("capacities", [])
    independent = True
    if len(reports) > 1:
        reports[-2]["origin_requests"] = -1
        independent = reports[-1]["origin_requests"] >= 0
    return dict(replays=calls, digest=digest, independent=independent, elapsed_us=elapsed_us)


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (all(row["independent"] is True and row["digest"] == baseline[key]["digest"]
                and row["replays"] == contract["replays"][key] for key, row in rows.items())
            and rows["limit-sized"]["replays"] < baseline["limit-sized"]["replays"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
