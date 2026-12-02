"""Measure where a bounded nondominated search tightens joint credit prices."""

from hashlib import sha256
from math import prod
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.joint_credit_envelope import incremental_bounds
from benchmarks.frozen_checked import run
from benchmarks.rsi_joint_marginal_credit import fixture, oracle
from engine.data import as_json

SUITE = "bounded-joint-credit-frontier"
PROTOCOL = "rsi/joint-credit-frontier-protocol-v1.json"
HARNESS = "benchmarks/rsi_joint_credit_frontier.py"
INPUTS = ("benchmarks/fixtures/joint_credit_envelope.py", "benchmarks/rsi_joint_marginal_credit.py")


def summary(options, eligible, other, credit, cap, candidate):
    actual, _ = oracle(options, eligible, other, credit, None)
    inputs = [(flag, (min(b - a for a, b in states), max(b - a for a, b in states)),
               (min(b for _, b in states), max(b for _, b in states)))
              for flag, states in zip(eligible, options, strict=True)]
    _, ceiling = incremental_bounds(inputs, other, credit)
    result = None if candidate is None else candidate(options, eligible, other[1], credit, ceiling, cap)
    return dict(target=actual[1], old=ceiling, cap=cap, combinations=prod(map(len, options)), result=result)


def named(name):
    if name in {"cutoff", "within-cap"}:
        sizes = 12 if name == "cutoff" else 7
        values = [2**i for i in range(sizes)]
        credit = 5000 if name == "cutoff" else 150
        return [[(0, size), (2 * size, 2 * size)] for size in values], [True] * sizes, (0, 0), credit, 256
    if name == "dominated":
        return [[(n, 2 * n + 1) for n in range(5)]] * 6, [True] * 6, (0, 0), 20, 64
    options, eligible, other, credit, _ = fixture(name)
    return options, eligible, other, credit, 64


def generated(cases, candidate):
    rng = Random(771)
    actual, found, no_search, probes, combinations, loose = [], 0, 0, 0, 0, 0
    for index in range(cases):
        count = rng.randint(2, 4)
        eligibility = [rng.randrange(5) != 0 for _ in range(count)]
        options = []
        for _ in eligibility:
            starts = sorted(rng.randrange(20) for _ in range(rng.randint(1, 4)))
            finishes = sorted(start + rng.randrange(1, 11) for start in starts)
            options.append(list(zip(starts, finishes, strict=True)))
        other = (0, rng.randrange(9) if index % 4 else None)
        row = summary(options, eligibility, other, rng.randrange(6, 52), 512, candidate)
        actual.append([row["target"], row["old"]])
        combinations += row["combinations"]
        loose += row["target"] < row["old"]
        if row["result"]:
            after = row["result"]
            found += after["exact"] is True and after["upper"] == after["witness"] == row["target"]
            no_search += after["pairs"] == 0
            probes += after["pairs"]
    return dict(cases=cases, matched=found, combinations=combinations,
                processed_pairs=probes, zero_search=no_search, loose=loose,
                targets=sha256(as_json(actual).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.joint_credit_frontier import maximize
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.joint_credit_frontier":
            raise
        maximize = None
    rows = {name: summary(*named(name), maximize) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"], maximize)
    return rows


def compare(rows, baseline, contract):
    for name, (upper, exact) in contract["expected"].items():
        row, old = rows[name], baseline[name]
        if old["result"] is not None or any(row[key] != old[key] for key in ("target", "old", "combinations", "cap")):
            return False
        result = row["result"]
        if (result is None or [result["upper"], result["exact"]] != [upper, exact]
                or not 0 <= result["pairs"] <= row["cap"]
                or not result["witness"] <= row["target"] <= result["upper"]
                or (exact and result["witness"] != upper)
                or (name in contract["without_search"] and result["pairs"] != 0)):
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (row["cases"] == row["matched"] == contract["trials"]
            and row["targets"] == old["targets"] and row["loose"] == old["loose"] >= contract["minimum_loose"]
            and row["zero_search"] >= contract["minimum_without_search"]
            and row["combinations"] == old["combinations"] > row["processed_pairs"] > 0)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
