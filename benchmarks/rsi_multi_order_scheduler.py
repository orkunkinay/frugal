"""Measure bounded large-queue planning against an independent integer-budget reference."""

from itertools import combinations
from pathlib import Path
from random import Random
from statistics import median
import sys
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_scheduler import input_for
from scripts import rsi

SUITE = "bounded-multi-order-scheduling"
PROTOCOL = "rsi/multi-order-scheduler-protocol-v1.json"
HARNESS = "benchmarks/rsi_multi_order_scheduler.py"
INPUTS = ("benchmarks/rsi_scheduler.py",)


def fixtures(name):
    if name == "small":
        yield [(12, 6, 5), (9, 5, 5), (9, 5, 5)], (10, 10, 3)
    elif name in {"single-choice", "zero-token"}:
        context = 0 if name == "zero-token" else 1
        yield [(60, 9, context), (12, 1, context)] + [(1, 2, context)] * 12, (10, context, 1)
    elif name == "context-pressure":
        yield [(20, 1, 10), (20, 4, 4), (20, 4, 4)] + [(1, 5, 5)] * 12, (10, 10, 3)
    elif name == "full-queue":
        yield [(index + 1, index % 10 + 1, index % 7 + 1) for index in range(64)], (10, 10, 3)
    else:
        random = Random(62397 if name == "holdout" else 1946)
        for _ in range(40 if name == "holdout" else 10):
            time, tokens, limit = random.randrange(7, 18), random.randrange(5, 19), random.randrange(1, 6)
            count = random.randrange(14, 42)
            yield [(random.randint(1, 55), random.randint(1, time), random.randrange(tokens + 1))
                   for _ in range(count)], (time, tokens, limit)


def optimum(work, budgets):
    time, tokens, limit = budgets
    states = {(0, 0, 0): 0}
    for value, seconds, context in work:
        additions = {}
        for (count, spent, used), total in states.items():
            if count < limit and spent + seconds <= time and used + context <= tokens:
                key = count + 1, spent + seconds, used + context
                additions[key] = max(additions.get(key, 0), states.get(key, 0), total + value)
        states.update(additions)
    return max(states.values())


def evaluate(work, budgets):
    state = input_for(work)
    duration, context, limit = budgets
    expected = optimum(work, budgets)
    calls = 0

    def count_combinations(items, size):
        nonlocal calls
        calls += 1
        return combinations(items, size)

    with patch.object(rsi, "combinations", count_combinations):
        result = rsi.plan(state, *budgets)
    samples = []
    for _ in range(7):
        started = perf_counter_ns()
        rsi.plan(state, *budgets)
        samples.append((perf_counter_ns() - started) / 1000)
    choices = result["choices"]
    ids = [row["id"] for row in choices]
    selected = [work[int(key[1:])] for key in ids]
    value = sum(row[0] for row in selected)
    seconds = sum(row[1] for row in selected)
    tokens = sum(row[2] for row in selected)
    valid = (len(set(ids)) == len(ids) <= limit and seconds <= duration and tokens <= context
             and value == sum(row["estimated_value_usd"] for row in choices) and value <= expected
             and result["remaining_seconds"] == duration - seconds and result["remaining_tokens"] == context - tokens
             and result["deferred"] == {key: "session-cap" for key in state["hypotheses"] if key not in ids}
             and result["selection"] == ("bounded-exact" if len(work) <= 12 else "greedy"))
    return dict(value=value, best=expected, ids=ids, valid=valid, combinations=calls, median_us=round(median(samples), 1))


def measure(contract):
    return {name: [evaluate(*data) for data in fixtures(name)] for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    def comparable(new, old, name):
        return (new["valid"] and new["best"] == old["best"] and new["value"] >= old["value"]
                and (new["combinations"] == 0 if name != "small" else all(
                    new[field] == old[field] for field in ("value", "ids", "combinations"))))

    return (all(len(rows[key]) == len(baseline[key]) and all(comparable(a, b, key)
                for a, b in zip(rows[key], baseline[key])) for key in rows)
            and all(rows[key][0]["value"] == value for key, value in contract["expected"].items())
            and len(rows["holdout"]) == 40 and sum(a["value"] > b["value"]
                for a, b in zip(rows["holdout"], baseline["holdout"])) >= contract["gain_cases"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
