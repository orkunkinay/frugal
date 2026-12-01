"""Compare a capacity replay with a warm-rate baseline and an independent LRU oracle."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter, perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load

SUITE = "cache-capacity-replay"
PROTOCOL = "rsi/cache-replay-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_replay.py"


def fixture(name):
    caps = [0, 1, 20, 40, 80]
    keys = [i % 40 for i in range(1000)]
    if name == "cold":
        keys = list(range(1000))
    elif name == "grouped":
        keys = [i // 25 for i in range(1000)]
    elif name == "bursts":
        keys = [(i % 25) + (i // 250 % 2) * 25 for i in range(1000)]
    elif name == "bounded-work":
        caps = list(range(0, 121, 8))
        keys = [i % 115 for i in range(20_000)]
    trace = [[key, 1024 if name == "cyclic" else 80 + 17 * (key % 59)] for key in keys]
    if name == "unknown-bytes":
        trace, caps = [[1, 0], [1, None], [2, 12], [1, 0], [3, None], [3, 0]], [0, 1, 2]
    if name == "unknown-hit":
        trace, caps = [[1, 0], [1, None], [2, 12]], [0, 1]
    if name == "single-entry":
        trace, caps = [[777777777, 0]], [0, 1]
    result = dict(version=1, strategy="lru", capacities=caps, requests=trace)
    if name == "raw-key":
        result["requests"][0][0] = "unredacted-test-key"
    if name == "unsupported-expiry":
        result["ttl_seconds"] = 60
    if name == "repeated-capacity":
        result["capacities"] = [0, 1, 1]
    if name == "oversize":
        result["requests"] = [[0, 12]] * 20_001
    if name == "negative-bytes":
        result["requests"][0][1] = -1
    return result


def expected(doc):
    results = []
    for capacity in doc["capacities"]:
        recency = []
        unknown = known = misses = 0
        for key, size in doc["requests"]:
            if key in recency:
                recency.remove(key)
            else:
                misses += 1
                unknown += size is None
                known += size or 0
            recency.insert(0, key)
            if len(recency) > capacity:
                recency.pop()
        results.append(dict(capacity=capacity, origin_requests=misses, origin_bytes=None if unknown else known,
                            known_origin_bytes=known, unknown_origin_responses=unknown))
    return dict(version=1, kind="projected", strategy="lru", requests=len(doc["requests"]),
                distinct_keys=len({row[0] for row in doc["requests"]}), capacities=results)


def baseline_case(name, invalid):
    if invalid:
        return dict(expected=None, legacy_read_error=None)
    doc = fixture(name)
    reference = expected(doc)
    # Existing warm formula: 40 compulsory reads per 1,000 requests. It has no capacity term.
    error = None
    if name in {"cyclic", "cold", "grouped", "bursts"}:
        error = sum(abs(row["origin_requests"] - 40) for row in reference["capacities"] if row["capacity"])
    return dict(expected=reference, legacy_read_error=error)


def candidate_case(name):
    from engine.cache_replay import replay_cache

    doc = fixture(name)
    try:
        started = perf_counter_ns()
        result = replay_cache(doc)
        elapsed_us = round((perf_counter_ns() - started) / 1000)
    except ValueError:
        result, elapsed_us = None, None
    return dict(observed=result, elapsed_us=elapsed_us, echoed_key="777777777" in as_json(result))


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    names = contract["scenarios"]
    passed = None
    if args.baseline_only:
        rows = {name: baseline_case(name, name in contract["invalid"]) for name in names}
    else:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        rows = {name: candidate_case(name) for name in names}
        passed = all(row["observed"] == baseline[name]["expected"] and row["echoed_key"] is False
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
