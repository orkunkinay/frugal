"""Replay identical cache workloads with and without write expiry."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cache_replay import replay_cache
from engine.data import as_json, load

SUITE = "timed-cache-replay"
PROTOCOL = "rsi/timed-cache-protocol-v1.json"
HARNESS = "benchmarks/rsi_timed_cache.py"


def fixture(name):
    capacities = [0, 1, 2]
    ttl = 5
    rows = [[key, 12, timestamp] for timestamp in (0, 10, 20) for key in (1, 2)]
    events = []
    if name == "same-second":
        rows = [[1, 12, second] for second in (0, 0, 4, 5, 5, 10)]
    elif name == "non-sliding":
        rows = [[1, second, second] for second in (0, 4, 5, 9, 10)]
    elif name == "expiry-before-eviction":
        rows = [[1, 10, 0], [2, 10, 3], [1, 10, 4], [3, 10, 5], [2, 10, 6]]
    elif name == "expire-before-invalidation":
        rows = [[1, 10, 0], [2, 20, 3], [1, 30, 5], [2, 40, 6], [1, 50, 7], [2, 60, 8]]
        events = [[2, 1], [3, 2], [5, None]]
    elif name == "unknown-size":
        rows = [[1, 0, 0], [1, None, 1], [1, None, 5], [2, 12, 6], [1, 10, 9]]
    elif name == "ordered-load":
        capacities = [0, 4, 64]
        rows = [[(i * 37) % 71, i % 31, (i // 64) * 2 + i // 4096] for i in range(20_000)]
        events = [[i * 127, (i * 11) % 71] for i in range(100)]
    elif name == "zero-ttl":
        ttl = 0
    elif name == "null-ttl":
        ttl = None
    elif name == "missing-time":
        rows[2].pop()
    elif name == "bad-order":
        rows[2][2] = 20
    elif name == "boolean-time":
        rows[0][2] = False
    elif name == "large-time":
        rows[-1][2] = 10**12 + 1
    document = dict(version=1, strategy="lru", capacities=capacities, requests=rows, ttl_seconds=ttl)
    if events:
        document["invalidations"] = events
    if name == "legacy":
        document.pop("ttl_seconds")
        document["requests"] = [row[:2] for row in rows]
    return document


def reference(document):
    rows, ttl = document["requests"], document["ttl_seconds"]
    result = []
    for capacity in document["capacities"]:
        stored = []
        misses = known = unknown = expired = discarded = 0
        events = {}
        for index, key in document.get("invalidations", []):
            events.setdefault(index, set()).add(key)
        for index, (key, size, second) in enumerate(rows):
            fresh = [(cached, written) for cached, written in stored if second - written < ttl]
            expired += len(stored) - len(fresh)
            stored = fresh
            if index in events:
                targets = events[index]
                retained = [(cached, written) for cached, written in stored if cached not in targets and None not in targets]
                discarded += len(stored) - len(retained)
                stored = retained
            keys = [cached for cached, _ in stored]
            if key in keys:
                stored.append(stored.pop(keys.index(key)))
                continue
            misses += 1
            unknown += size is None
            known += size or 0
            if capacity:
                stored.append((key, second))
                stored = stored[-capacity:]
        row = dict(capacity=capacity, expired_cached_entries=expired, origin_requests=misses,
                   known_origin_bytes=known, unknown_origin_responses=unknown, origin_bytes=None if unknown else known)
        if events:
            row["discarded_cached_entries"] = discarded
        result.append(row)
    return result


def measure(name, baseline, contract):
    document = fixture(name)
    if baseline:
        document.pop("ttl_seconds", None)
        document["requests"] = [row[:2] for row in document["requests"]]
    started = perf_counter_ns()
    try:
        result = replay_cache(document)
    except ValueError as error:
        return dict(error=str(error), digest=None, capacities=None, oracle=None)
    elapsed_us = round((perf_counter_ns() - started) / 1000)
    rows = result["capacities"]
    matches = None
    if not baseline and name != "legacy" and name not in contract["errors"]:
        matches = rows == reference(document) and result["ttl_seconds"] == document["ttl_seconds"]
    return dict(error=None, digest=hashlib.sha256(as_json(result).encode()).hexdigest(),
                capacities=rows, oracle=matches, elapsed_us=elapsed_us)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter_ns()
    rows = {name: measure(name, args.baseline_only, contract) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(
            row["error"] == contract["errors"][key] if key in contract["errors"] else
            row["digest"] == baseline[key]["digest"] if key == "legacy" else
            row["oracle"] is True and (key not in contract["differences"] or
                [after["origin_requests"] - before["origin_requests"]
                 for before, after in zip(baseline[key]["capacities"], row["capacities"])] == contract["differences"][key])
            for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter_ns() - started) / 1_000_000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
