"""Compare planning quality after excluding trials that cannot fit the current session."""

from itertools import combinations
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_scheduler import input_for
from scripts import rsi

SUITE = "ignore-infeasible-scheduling-options"
PROTOCOL = "rsi/feasible-scheduler-protocol-v1.json"
HARNESS = "benchmarks/rsi_feasible_scheduler.py"
INPUTS = ("benchmarks/rsi_scheduler.py",)


def fixtures(name):
    work = [(12, 6, 5), (9, 5, 5), (9, 5, 5)]
    budgets = 10, 10, 3
    if name == "short":
        yield work, budgets, {}
    elif name == "empty":
        yield [(3, 11, 4), (1, 1, 11)] * 32, budgets, {}
    elif name == "zero-token":
        yield [(score, seconds, 0) for score, seconds, _ in work] + [(20, 1, 1)] * 10, (10, 0, 3), {}
    elif name == "time-trap":
        yield work + [(30, 11, 1)] * 10, budgets, {}
    elif name == "context-trap":
        yield [(6, 2, 9), (8, 3, 4), (8, 3, 5)] + [(30, 1, 11)] * 10, (8, 9, 3), {}
    elif name == "authorized-only":
        yield work + [(30, 1, 1)] * 3 + [(30, 11, 1)] * 10, budgets, {
            3: {"risk": "high"}, 4: {"experiment_usd": 1}, 5: {"risk": "medium", "experiment_usd": 2}}
    elif name == "boundary":
        yield work + [(1, 10, 10)] * 9 + [(30, 11, 1)] * 52, budgets, {}
    elif name == "large":
        yield [(index + 1, index % 10 + 1, index % 7 + 1) for index in range(64)], budgets, {}
    else:
        random = Random(2116)
        for _ in range(60):
            time, tokens, count = random.randrange(2, 20), random.randrange(1, 18), random.randrange(1, 7)
            size = random.randrange(3, 13)
            work = [(random.randrange(1, 25), random.randrange(1, time + 1), random.randrange(tokens + 1))
                    for _ in range(size)]
            padding = [(random.randrange(1, 25), time + 1, random.randrange(tokens + 1))
                       for _ in range(random.randrange(13 - size, 65 - size))]
            yield work + padding, (time, tokens, count), {}


def oracle(work, time, tokens, count):
    best = 0
    for size in range(1, min(count, len(work)) + 1):
        for group in combinations(work, size):
            if sum(item[1] for item in group) <= time and sum(item[2] for item in group) <= tokens:
                best = max(best, sum(item[0] for item in group))
    return best


def evaluate(work, budgets, auth):
    total_time, total_tokens, limit = budgets
    state = input_for(work)
    for index, fields in auth.items():
        state["hypotheses"][f"h{index:02}"]["estimate"].update(fields)
    feasible = [item for index, item in enumerate(work)
                if index not in auth and item[1] <= total_time and item[2] <= total_tokens]
    groups = 0

    def counted(items, size):
        nonlocal groups
        for group in combinations(items, size):
            groups += 1
            yield group

    with patch.object(rsi, "combinations", counted):
        result = rsi.plan(state, *budgets)
    ids = [row["id"] for row in result["choices"]]
    value, time, tokens = (sum(int(row[key]) for row in result["choices"])
                           for key in ("estimated_value_usd", "seconds", "tokens"))
    deferrals = {key: ("needs-review-or-paid-authorization" if index in auth else "session-cap")
                 for index, key in enumerate(state["hypotheses"]) if key not in ids}
    valid = (time <= total_time and tokens <= total_tokens and len(set(ids)) == len(ids) <= limit
             and all(f"h{index:02}" not in ids for index in auth) and result["deferred"] == deferrals
             and result["remaining_seconds"] == total_time - time and result["remaining_tokens"] == total_tokens - tokens)
    exact = len(feasible) <= 12
    correct = valid and (not exact or value == oracle(feasible, *budgets))
    correct &= result["selection"] == ("bounded-exact" if exact else "greedy")
    return dict(value=value, ids=ids, mode=result["selection"], correct=correct, groups=groups)


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        runs = [evaluate(*data) for data in fixtures(name)]
        if name == "seeded":
            rows[name] = dict(correct=sum(row["correct"] for row in runs), value=sum(row["value"] for row in runs),
                              groups=max(row["groups"] for row in runs), count=len(runs))
        else:
            rows[name] = runs[0]
    return rows


def compare(rows, baseline, contract):
    return (all(row["groups"] <= 4095 and row["value"] >= baseline[key]["value"]
                and (row["correct"] == row["count"] == 60 if key == "seeded" else row["correct"] is True)
                for key, row in rows.items()) and all(rows[key]["value"] == value for key, value in contract["expected"].items())
            and all(rows[key] == baseline[key] for key in contract["unchanged"])
            and rows["large"]["groups"] == 0 and rows["time-trap"]["value"] > baseline["time-trap"]["value"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
