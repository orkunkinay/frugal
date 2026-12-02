"""Compare a constrained replay choice with exhaustive whole-millisecond waits."""

import hashlib
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_coalescing_wait import oracle
from engine.coalescing import replay_coalescing
from engine.data import as_json

SUITE = "coalescing-latency-constrained-selection"
PROTOCOL = "rsi/coalescing-selection-protocol-v1.json"
HARNESS = "benchmarks/rsi_coalescing_selection.py"
ORACLE = "benchmarks/rsi_coalescing_wait.py"


def fixtures(name):
    rows, limit = [[1, 200, index, 40] for index in range(12)], 0
    if name == "slow-leader":
        rows, limit = [[1, 40, 0, 200], [1, 40, 10, 5], [1, 40, 20, 5]], 20
    elif name in {"just-threshold", "tie-plateau", "explicit-wait", "unknown-bytes"}:
        rows, limit = [[1, 50, 0, 20], [1, 50, 5, 2], [1, 50, 10, 2]], 10 if name == "just-threshold" else 12
        if name == "unknown-bytes":
            rows[2][1] = None
    elif name == "no-overlap":
        rows, limit = [[1, 10, index * 5, 5] for index in range(3)], 50
    elif name == "zero-duration":
        rows = [[1, 2, 0, 0], [1, 2, 0, 10], [1, 2, 0, 10], [1, 2, 10, 0]]
    elif name == "negative-limit":
        limit = -1
    elif name == "fractional-limit":
        limit = 0.5
    elif name == "seeded":
        random = Random(8332)
        for _ in range(60):
            rows = sorted([[random.randrange(7), random.choice([0, 4, 20, None]), random.randrange(30),
                            random.randrange(18)] for _ in range(random.randint(2, 30))], key=lambda row: row[2])
            yield dict(version=1, requests=rows, max_extra_latency_ms=random.randrange(15))
        return
    document = dict(version=1, requests=rows)
    if name != "ordinary":
        document["max_extra_latency_ms"] = limit
    if name == "explicit-wait":
        document["wait_budget_ms"] = 5
    yield document


def expected(document, base):
    rows = document["requests"]
    limit = document["max_extra_latency_ms"]
    alternatives = [oracle(rows, wait) for wait in range(1 + max(row[3] for row in rows))]
    feasible = [row for row in alternatives if row["max_extra_latency_ms"] <= limit]
    best = min(feasible, key=lambda row: (row["origin_requests"], row["wait_budget_ms"]))
    if best["avoided_origin_requests"]:
        return dict(best, allowed_extra_latency_ms=limit, strategy="bounded-wait")
    standalone = dict(base["standalone"], wait_budget_ms=None, fallback_requests=0, avoided_origin_requests=0,
                      avoided_origin_bytes=None if base["standalone"]["origin_bytes"] is None else 0,
                      slower_requests=0, max_extra_latency_ms=0)
    return dict(standalone, allowed_extra_latency_ms=limit, strategy="standalone")


def measure(contract):
    results = {}
    for name in contract["scenarios"]:
        raw = hashlib.sha256()
        valid = True
        choice = error = None
        count = 0
        for test in fixtures(name):
            base = replay_coalescing({key: value for key, value in test.items() if key != "max_extra_latency_ms"})
            raw.update(as_json(base).encode())
            count += 1
            try:
                actual = replay_coalescing(test)
            except ValueError as problem:
                error = str(problem)
                valid = False
                continue
            option = actual.pop("latency_constrained", None)
            valid &= actual == base
            if name == "ordinary":
                valid &= option is None
                continue
            valid &= option == expected(test, base)
            if option and name != "seeded":
                choice = dict(strategy=option["strategy"], wait=option["wait_budget_ms"],
                              origins=option["origin_requests"], extra=option["max_extra_latency_ms"])
        results[name] = dict(raw=raw.hexdigest(), correct=valid, choice=choice, error=error, fixtures=count)
    return results


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"]
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else row["correct"] is True
                    and (key not in contract["choices"] or row["choice"] == contract["choices"][key]))
               and row["fixtures"] == (60 if key == "seeded" else 1) for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(ORACLE,))
