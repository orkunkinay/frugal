"""Check resource and latency bounds for optional timed coalescing fallbacks."""

import argparse
import hashlib
from pathlib import Path
from random import Random
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.coalescing import replay_coalescing
from engine.data import as_json, load

SUITE = "coalescing-wait-budget"
PROTOCOL = "rsi/coalescing-wait-protocol-v1.json"
HARNESS = "benchmarks/rsi_coalescing_wait.py"


def fixture(name):
    rows, wait = [[1, 200, index, 40] for index in range(12)], 40
    if name == "slow-leader":
        rows, wait = [[1, 200, 0, 200], [1, 200, 10, 5], [1, 200, 20, 5]], 20
    elif name == "losing-fallback":
        rows, wait = [[1, 100, 0, 100], [1, 100, 10, 400], [2, 90, 110, 50]], 5
    elif name == "equal-boundary":
        rows, wait = [[1, 50, 0, 20], [1, 50, 5, 7], [1, 50, 10, 7]], 15
    elif name == "zero-wait":
        rows, wait = [[1, 50, 0, 5], [1, 50, 1, 9], [1, 50, 5, 0]], 0
    elif name == "unknown-bytes":
        rows, wait = [[1, 10, 0, 30], [1, None, 5, 5]], 10
    elif name == "mixed-load":
        generator = Random(7131)
        rows, wait = sorted([[generator.randrange(16), generator.randrange(100),
                             generator.randrange(100), generator.randrange(40)] for _ in range(400)],
                            key=lambda row: row[2]), 7
    elif name == "invalid-wait":
        wait = -1
    elif name == "fractional-wait":
        wait = 1.5
    elif name == "null-wait":
        wait = None
    document = dict(version=1, requests=rows)
    if name != "ordinary":
        document["wait_budget_ms"] = wait
    return document


def oracle(rows, wait):
    # Only leaders can be joined. Track their original intervals separately from all charged calls.
    leaders, work, delays = [], [], []
    fallbacks = 0
    for key, size, arrival, duration in rows:
        match = [finish for other, start, finish in leaders if other == key and start <= arrival < finish]
        if not match:
            leaders.append((key, arrival, arrival + duration))
            work.append((arrival, arrival + duration, size))
            delays.append(duration)
            continue
        finish, = match
        timeout = arrival + wait
        if finish <= timeout:
            delays.append(finish - arrival)
        else:
            fallbacks += 1
            work.append((timeout, timeout + duration, size))
            delays.append(min(finish, timeout + duration) - arrival)
    times = {start for start, end, _ in work if start < end}
    peak = max((sum(start <= time < end for start, end, _ in work) for time in times), default=0)
    p95 = sorted(delays)[(95 * len(delays) + 99) // 100 - 1]
    known = sum(size or 0 for _, _, size in work)
    unknown = sum(size is None for _, _, size in work)
    original_unknown = any(row[1] is None for row in rows)
    extra = [delay - row[3] for delay, row in zip(delays, rows)]
    return dict(wait_budget_ms=wait, fallback_requests=fallbacks, origin_requests=len(work),
                peak_origin_in_flight=peak, p95_latency_ms=p95, max_latency_ms=max(delays),
                known_origin_bytes=known, origin_bytes=None if unknown else known,
                unknown_origin_responses=unknown, avoided_origin_requests=len(rows) - len(work),
                avoided_origin_bytes=None if original_unknown else sum(row[1] for row in rows) - known,
                slower_requests=sum(delta > 0 for delta in extra), max_extra_latency_ms=max(0, max(extra)))


def measure(name, baseline, contract):
    document = fixture(name)
    if baseline:
        document.pop("wait_budget_ms", None)
    try:
        result = replay_coalescing(document)
    except ValueError as error:
        return dict(error=str(error), raw=None, bounded=None)
    alternative = result.pop("bounded_wait", None)
    digest = hashlib.sha256(as_json(result).encode()).hexdigest()
    if not baseline and name != "ordinary" and name not in contract["errors"]:
        expected = oracle(document["requests"], document["wait_budget_ms"])
        assert alternative["max_extra_latency_ms"] <= document["wait_budget_ms"]
        assert alternative["origin_requests"] <= result["standalone"]["origin_requests"]
        return dict(raw=digest, bounded=alternative, correct=alternative == expected)
    return dict(raw=digest, bounded=alternative)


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
    started = perf_counter()
    rows = {name: measure(name, args.baseline_only, contract) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row.get("error") == contract["errors"][key] if key in contract["errors"] else
                     row["raw"] == baseline[key]["raw"] and (row["bounded"] is None if key == "ordinary" else
                         row["correct"] is True and (key not in contract["target"] or
                         dict(fallbacks=row["bounded"]["fallback_requests"], avoided=row["bounded"]["avoided_origin_requests"],
                              extra=row["bounded"]["max_extra_latency_ms"]) == contract["target"][key]))
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
