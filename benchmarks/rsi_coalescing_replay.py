"""Compare overlapping equivalent operations with standalone origin work."""

import argparse
import hashlib
from pathlib import Path
from random import Random
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load

SUITE = "coalescing-overlap-replay"
PROTOCOL = "rsi/coalescing-replay-protocol-v1.json"
HARNESS = "benchmarks/rsi_coalescing_replay.py"


def fixture(name):
    rows = [[1, 200, index, 40] for index in range(12)]
    if name == "disjoint":
        rows = [[1, 20, index * 20, 20] for index in range(12)]
    elif name == "mixed":
        rows = [[index % 2, 50, index, 20] for index in range(8)]
    elif name == "slow-leader":
        rows = [[1, 200, 0, 200], [1, 200, 10, 5], [1, 200, 20, 5]]
    elif name == "unknown":
        rows = [[1, None, 0, 10], [1, 20, 2, 10], [2, 40, 3, 20], [2, None, 4, 20]]
    elif name == "zero-duration":
        rows = [[1, 2, 0, 0], [1, 2, 0, 10], [1, 2, 0, 10], [1, 2, 10, 0]]
    elif name == "irregular":
        random = Random(7671)
        rows = sorted([[random.randrange(15), random.choice([0, None, 25, 80]),
                        random.randrange(300), random.randrange(30)] for _ in range(700)],
                      key=lambda row: row[2])
    elif name == "empty":
        rows.clear()
    elif name == "out-of-order":
        rows[-1][2] = 1
    elif name == "invalid-duration":
        rows[0][-1] = True
    elif name == "invalid-size":
        rows[0][1] = -1
    return dict(version=1, requests=rows)


def oracle(rows, shared):
    starts = []
    delays = []
    peak = 0
    for key, size, arrival, duration in rows:
        pending = [job for job in starts if job[2] <= arrival < job[3]]
        matching = [job for job in pending if job[0] == key]
        if shared and matching:
            assert len(matching) == 1
            delays.append(matching[0][3] - arrival)
        else:
            starts.append((key, size, arrival, arrival + duration))
            peak = max(peak, len(pending) + (duration > 0))
            delays.append(duration)
    ordered = sorted(delays)
    known = sum(size or 0 for _, size, _, _ in starts)
    unknown = sum(size is None for _, size, _, _ in starts)
    p95 = ordered[(len(ordered) * 95 + 99) // 100 - 1]
    return (dict(origin_requests=len(starts), origin_bytes=None if unknown else known,
                 known_origin_bytes=known, unknown_origin_responses=unknown, peak_origin_in_flight=peak,
                 p95_latency_ms=p95, max_latency_ms=max(delays)), delays)


def measure(name, candidate, contract):
    document = fixture(name)
    rows = document["requests"]
    if candidate is None:
        return dict(standalone=None if name in contract["errors"] else oracle(rows, False)[0])
    try:
        result = candidate(document)
    except ValueError as problem:
        return dict(error=str(problem))
    standalone, one = oracle(rows, False)
    joined, two = oracle(rows, True)
    assert result["kind"] == "projected" and result["requests"] == len(rows)
    reduction = result["avoided_origin_requests"]
    changes = dict(avoided=reduction, slower=result["slower_requests"], extra=result["max_extra_latency_ms"])
    expected_changes = dict(avoided=standalone["origin_requests"] - joined["origin_requests"],
                            slower=sum(after > before for before, after in zip(one, two)),
                            extra=max(0, *[after - before for before, after in zip(one, two)]))
    left, right = standalone["origin_bytes"], joined["origin_bytes"]
    expected_bytes = None if None in (left, right) else left - right
    return dict(standalone=result["standalone"], coalesced=result["coalesced"], changes=changes,
                oracle=result["standalone"] == standalone and result["coalesced"] == joined
                and changes == expected_changes and result["avoided_origin_bytes"] == expected_bytes)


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
    candidate = None
    if not args.baseline_only:
        from engine.coalescing import replay_coalescing

        candidate = replay_coalescing
    started = perf_counter()
    rows = {name: measure(name, candidate, contract) for name in contract["scenarios"]}
    passed = None
    if candidate is not None:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row.get("error") == contract["errors"][key] if key in contract["errors"] else
                     row["oracle"] is True and row["standalone"] == baseline[key]["standalone"]
                     and (key not in contract["target"] or row["changes"] == contract["target"][key])
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
