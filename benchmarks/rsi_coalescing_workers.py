"""Compare origin work in one sharing scope and across worker-local scopes."""

import hashlib
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_coalescing_replay import oracle as work_oracle
from benchmarks.rsi_coalescing_selection import expected as latency_oracle
from benchmarks.rsi_coalescing_wait import oracle as wait_oracle
from engine.coalescing import replay_coalescing
from engine.data import as_json

SUITE = "instance-local-coalescing"
PROTOCOL = "rsi/coalescing-workers-protocol-v1.json"
HARNESS = "benchmarks/rsi_coalescing_workers.py"
INPUTS = ("benchmarks/rsi_coalescing_replay.py", "benchmarks/rsi_coalescing_selection.py",
          "benchmarks/rsi_coalescing_wait.py")


def fixtures(name):
    rows = [[1, 200, index, 40] for index in range(12)]
    workers = [index % 4 for index in range(len(rows))]
    args = {}
    if name == "one-worker":
        workers = [797] * len(rows)
    elif name == "key-affinity":
        workers = [index % 2 for index in range(len(rows))]
        rows = [[worker, size, arrival, duration] for worker, (_, size, arrival, duration) in zip(workers, rows)]
    elif name in {"reversal", "limited"}:
        rows = [[1, 50, 0, 10], [1, 50, 1, 100], [1, 50, 10, 1], [1, 50, 11, 1], [1, 50, 12, 1]]
        workers = [0, 1, 1, 1, 1]
        if name == "limited":
            args.update(wait_budget_ms=5, max_extra_latency_ms=10)
    elif name == "bounded":
        args["wait_budget_ms"] = 11
    elif name == "unknown-bytes":
        rows[4][1] = None
        args["max_extra_latency_ms"] = 2
    elif name == "seeded":
        random = Random(9319)
        for _ in range(40):
            rows = sorted([[random.randrange(7), random.choice([0, 4, 20, None]), random.randrange(25),
                            random.randrange(18)] for _ in range(random.randint(2, 26))], key=lambda row: row[2])
            yield dict(version=1, requests=rows, worker_ids=[random.randrange(3) for _ in rows],
                       wait_budget_ms=random.randrange(15), max_extra_latency_ms=random.randrange(15))
        return
    elif name == "missing-worker":
        workers.pop()
    elif name == "bad-worker":
        workers[0] = True
    elif name == "null-workers":
        workers = None
    document = dict(version=1, requests=rows, **args)
    if name != "ordinary":
        document["worker_ids"] = workers
    yield document


def expected(test, base):
    workers = test["worker_ids"]
    rows = [[(worker, key), size, start, duration]
            for worker, (key, size, start, duration) in zip(workers, test["requests"], strict=True)]
    shared, delays = work_oracle(rows, True)
    standalone, initial = work_oracle(rows, False)
    x, y = standalone["origin_bytes"], shared["origin_bytes"]
    extra = [after - before for before, after in zip(initial, delays, strict=True)]
    result = dict(workers=len(set(workers)), coalesced=shared,
                  avoided_origin_requests=standalone["origin_requests"] - shared["origin_requests"],
                  avoided_origin_bytes=None if None in (x, y) else x - y,
                  slower_requests=sum(change > 0 for change in extra), max_extra_latency_ms=max(0, max(extra)))
    if "wait_budget_ms" in test:
        result["bounded_wait"] = wait_oracle(rows, test["wait_budget_ms"])
    if "max_extra_latency_ms" in test:
        result["latency_constrained"] = latency_oracle(dict(test, requests=rows), base)
    return result


def measure(contract):
    output = {}
    for name in contract["scenarios"]:
        digest = hashlib.sha256()
        choice = error = None
        valid = independent = True
        count = 0
        for test in fixtures(name):
            base = replay_coalescing({key: value for key, value in test.items() if key != "worker_ids"})
            digest.update(as_json(base).encode())
            count += 1
            try:
                actual = replay_coalescing(test)
            except ValueError as problem:
                error = str(problem)
                valid = False
                continue
            local = actual.pop("worker_local", None)
            valid &= actual == base
            if name == "ordinary":
                valid &= local is None
            else:
                valid &= local == expected(test, base)
                if local is not None and name != "seeded":
                    choice = {"workers": local["workers"], "global": actual["coalesced"]["origin_requests"],
                              "local": local["coalesced"]["origin_requests"]}
                if name == "one-worker" and local is not None:
                    local["coalesced"]["origin_requests"] = -1
                    independent &= actual["coalesced"]["origin_requests"] >= 0
        output[name] = dict(raw=digest.hexdigest(), choice=choice, error=error, correct=valid,
                            independent=independent, fixtures=count)
    return output


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and row["independent"] is True
               and row["fixtures"] == (40 if key == "seeded" else 1)
               and (row["error"] == contract["errors"][key] if key in contract["errors"] else row["correct"] is True
                    and (key not in contract["choices"] or row["choice"] == contract["choices"][key]))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
