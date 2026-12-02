"""Validate a worker-local HTTP digest replay against independently split traces."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_http_validator_replay import expected_work, trace
from engine.data import as_json
from engine.http_revalidation import replay_revalidation

SUITE = "worker-local-http-validator"
PROTOCOL = "rsi/scoped-http-validator-protocol-v1.json"
HARNESS = "benchmarks/rsi_scoped_http_validator.py"
ORACLE = "benchmarks/rsi_http_validator_replay.py"
COUNTS = ("renders", "hashes", "lookups", "hits", "writes", "evictions")


def scoped(requests, scopes, capacities=(0, 1, 2)):
    return dict(trace(requests, capacities), scope_ids=scopes)


FIXTURES = {
    "one": scoped([[0, 10, False], [0, 10, True]] * 3, [7] * 6),
    "fanout": scoped([[0, 10, index != 0] for index in range(12)], [0, 1, 2, 3] * 3),
    "isolation": scoped([[identity, 2, identity == 0 and index > 0]
                         for index, identity in enumerate([0, 1, 2, 0, 3, 4, 0, 5, 6, 0, 7, 8])],
                        [0, 1, 1] * 4),
    "gap": scoped([[0, 1, False], [0, 1, True], [None, None, False], [0, 5, True], [0, 5, True]], [1, 2, 1, 1, 2]),
    "restart": scoped([[0, 5, False]] + [[0, 5, True]] * 4, [0, 0, 1, 1, 2]),
    "zero": scoped([[0, 5, False], [0, 5, True]], [0, 1], (0,)),
    "opaque": scoped([[2**31 - 1, 15, True], [2**31 - 1, 15, True]], [2**31 - 1, 0]),
}
INVALID_IDS = (None, [], [0, True], [0, "worker"], [0, -1], [0, 2**31])


def oracle(raw):
    ids = raw["scope_ids"]
    groups = [[row for row, actual in zip(raw["requests"], ids, strict=True) if actual == scope] for scope in set(ids)]
    output = []
    for capacity in raw["capacities"]:
        rows = [expected_work(group, capacity) for group in groups]
        output.append(dict(capacity_per_scope=capacity, sum_of_scope_capacities=capacity * len(groups),
                           sum_of_scope_peak_entries=sum(row["peak_entries"] for row in rows),
                           **{field: sum(row[field] for row in rows) for field in COUNTS}))
    return dict(scopes=len(groups), retained=output)


def observe(raw, available):
    old = replay_revalidation({key: value for key, value in raw.items() if key != "scope_ids"})
    hashed = sha256(as_json(old).encode()).hexdigest()
    saved = as_json(raw)
    try:
        comparison = replay_revalidation(raw)
    except ValueError as error:
        return dict(ordinary=hashed, error=str(error), example=None, oracle=None, unchanged=as_json(raw) == saved)
    assert available
    by_worker = comparison.pop("scope_local")
    return dict(ordinary=hashed, error=None, example=[by_worker["scopes"],
             [row["renders"] for row in by_worker["retained"]], [row["renders"] for row in old["retained"]]],
                oracle=by_worker == oracle(raw) and comparison == old, unchanged=as_json(raw) == saved)


def measure(contract):
    try:
        available = "scope_local" in replay_revalidation(FIXTURES["one"])
    except ValueError:
        available = False
    result = {key: observe(raw, available) for key, raw in FIXTURES.items()}
    invalid = 0
    controls = [dict(FIXTURES["zero"], scope_ids=value) for value in INVALID_IDS]
    controls.append(scoped([[1, 1, True]] * 65, list(range(65))))
    for raw in controls:
        try:
            replay_revalidation(raw)
        except ValueError:
            invalid += 1
    result["invalid"] = invalid
    seen = matches = 0
    rng = Random(4371)
    for _ in range(contract["trials"]):
        rows = [[rng.choice([None, 0, 1, 2, 3, 4]), rng.choice([None, 0, 9]), rng.choice([True, False])]
                for _ in range(rng.randrange(1, 41))]
        raw = scoped(rows, [rng.randrange(5) for _ in rows], sorted(rng.sample(range(10), 4)))
        if available:
            matches += replay_revalidation(raw)["scope_local"] == oracle(raw)
            seen += 1
    result["seeded"] = dict(seen=seen, matches=matches, trials=contract["trials"])
    if available:
        raw = scoped([[0, 10, True]] * 20000, [index % 64 for index in range(20000)])
        report = replay_revalidation(raw)
        local = report["scope_local"]
        result["stress"] = [local["scopes"], report["retained"][1]["renders"], local["retained"][1]["renders"],
                            local["retained"][1]["sum_of_scope_peak_entries"], report["avoided_body"]["bytes"]]
    else:
        result["stress"] = None
    return result


def compare(rows, baseline, contract):
    return (baseline["seeded"]["seen"] == 0 and baseline["stress"] is None
            and baseline["invalid"] == rows["invalid"] == contract["invalid"]
            and rows["seeded"]["seen"] == rows["seeded"]["matches"] == rows["seeded"]["trials"] == contract["trials"]
            and rows["stress"] == contract["stress"]
            and all(rows[key] == dict(ordinary=baseline[key]["ordinary"], error=None, example=expected,
                                      oracle=True, unchanged=True) and baseline[key]["error"] == contract["legacy_error"]
                    for key, expected in contract["examples"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(ORACLE,))
