"""Replay small exact experiment plans with tight, loose and fractional budgets."""

from fractions import Fraction
import hashlib
from itertools import combinations
from pathlib import Path
from random import Random
from statistics import median
import sys
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_scheduler import input_for
from engine.data import as_json
from scripts import rsi

SUITE = "bounded-exact-queue-search"
PROTOCOL = "rsi/short-plan-search-protocol-v1.json"
HARNESS = "benchmarks/rsi_short_plan_search.py"
INPUTS = ("benchmarks/rsi_scheduler.py",)


def workloads(name):
    if name == "tight":
        yield [(index + 5, index % 3 + 1, index % 4 + 1) for index in range(12)], (8, 12, 5)
    elif name == "large-limit":
        yield [(index + 5, index % 3 + 1, index % 4 + 1) for index in range(12)], (10, 30, 10)
    elif name == "equal-value":
        yield [(10, 2, 1)] * 12, (12, 20, 10)
    elif name == "late-optimum":
        yield [(11, 3, 7)] * 6 + [(8, 4, 3)] * 6, (16, 12, 4)
    elif name == "fractional":
        yield [("10.0000000000000000000000000001", ".3333333333333333333333333333", "1.7"),
               (9, ".25", 2)] * 6, ("1.5", "9.5", 5)
    elif name == "small":
        yield [(12, 6, 5), (9, 5, 5), (9, 5, 5)], (10, 10, 3)
    elif name == "all-fit":
        yield [(index + 2, 1, 1) for index in range(8)], (16, 16, 8)
    elif name == "large-queue":
        yield [(index + 2, index % 6 + 1, index % 8) for index in range(32)], (12, 16, 6)
    else:
        random = Random(672879)
        for _ in range(80):
            count = random.randint(7, 12)
            time, tokens, limit = random.randint(7, 18), random.randint(4, 22), random.randint(1, 10)
            yield [(random.randint(1, 25), random.randint(1, time), random.randint(0, tokens))
                   for _ in range(count)], (time, tokens, limit)


def reference(work, cap):
    time, tokens, limit = cap
    if len(work) > 12:
        return None
    if any(isinstance(quantity, str) for row in work for quantity in row):
        work = [tuple(map(Fraction, row)) for row in work]
        time, tokens = Fraction(time), Fraction(tokens)
    best = 0
    for size in range(1, min(limit, len(work)) + 1):
        for group in combinations(work, size):
            if sum(item[1] for item in group) <= time and sum(item[2] for item in group) <= tokens:
                best = max(best, sum(item[0] for item in group))
    return best


def case(work, limits):
    state = input_for(work)
    exhaustive = visits = 0

    def counted_combinations(offers, size):
        nonlocal exhaustive
        for group in combinations(offers, size):
            exhaustive += 1
            yield group

    def profile(frame, event, arg):
        nonlocal visits
        if event == "call" and frame.f_code.co_name == "visit_group" and frame.f_code.co_filename == rsi.__file__:
            visits += 1

    with patch.object(rsi, "combinations", counted_combinations):
        sys.setprofile(profile)
        try:
            report = rsi.plan(state, *limits)
        finally:
            sys.setprofile(None)
    result = sum((Fraction(item["estimated_value_usd"]) for item in report["choices"]), Fraction(0))
    target = reference(work, limits)
    times = []
    for _ in range(9):
        started = perf_counter_ns()
        rsi.plan(state, *limits)
        times.append(perf_counter_ns() - started)
    digest = hashlib.sha256(as_json(report).encode()).hexdigest()
    return dict(digest=digest, groups=exhaustive, branches=visits, exact=target is None or result == target,
                median_us=round(median(times) / 1000, 1))


def measure(contract):
    return {name: [case(*workload) for workload in workloads(name)] for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, cases in rows.items():
        if len(cases) != len(baseline[name]) or not all(
            candidate["exact"] and candidate["digest"] == old["digest"] and old["branches"] == 0
            for candidate, old in zip(cases, baseline[name], strict=True)
        ):
            return False
    for name in contract["improve"]:
        candidate, old = rows[name][0], baseline[name][0]
        if candidate["groups"] or not 0 < candidate["branches"] <= old["groups"] * contract["max_fraction"] / 100:
            return False
    return (len(rows["seeded"]) == contract["trials"]
            and all(rows[name][0]["groups"] == baseline[name][0]["groups"] and rows[name][0]["branches"] == 0
                    for name in contract["keep"])
            and sum(row["groups"] + row["branches"] for row in rows["seeded"])
            < sum(row["groups"] for row in baseline["seeded"]))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
