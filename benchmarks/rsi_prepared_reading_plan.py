"""Prepare a safe budget reading plan with one pricing metadata pass."""

from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.robust_reading_order import choose_first as original
from benchmarks.frozen_checked import run
from benchmarks.rsi_bounded_usage_quotes import DATE, PROFILES
from benchmarks.rsi_robust_reading_order import cases, generated
from engine import usage_quotes

SUITE = "prepared-robust-reading-plan"
PROTOCOL = "rsi/prepared-reading-plan-protocol-v1.json"
HARNESS = "benchmarks/rsi_prepared_reading_plan.py"
INPUTS = ("benchmarks/rsi_robust_reading_order.py", "benchmarks/rsi_budget_reading_value.py", "benchmarks/rsi_bounded_usage_quotes.py")


def named():
    workloads = cases()
    data, options, training, evaluation = workloads["cheap-resolves-common"]
    alternate = dict(data, accounts=dict(data["accounts"], other="scope"), budget=35,
                     usage=dict(data["usage"], **{"other/logs": {"unit": "count", "value": 3}}))
    workloads["two-accounts"] = alternate, options, training, evaluation
    return workloads


def counted(fn, data, options, training):
    original_quote = usage_quotes.quote
    original_curve = usage_quotes.charge_curve
    calls = []
    curves = []

    def quote(*args, **kwargs):
        calls.append(None)
        return original_quote(*args, **kwargs)

    def curve(*args, **kwargs):
        curves.append(None)
        return original_curve(*args, **kwargs)

    with patch.object(usage_quotes, "quote", quote), patch.object(usage_quotes, "charge_curve", curve):
        result = fn(data, PROFILES, options, training, DATE)
    return dict(plan=result, quotes=len(calls), curves=len(curves))


def measure(contract):
    try:
        from benchmarks.fixtures.prepared_reading_plan import choose_prepared
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.prepared_reading_plan":
            raise
        choose_prepared = None
    rows = {}
    for name, (data, options, training, _) in named().items():
        rows[name] = dict(original=counted(original, data, options, training),
                          prepared=counted(choose_prepared, data, options, training) if choose_prepared else None)
    rows["seeded"] = dict(original=generated(contract["trials"], original),
                          prepared=generated(contract["trials"], choose_prepared) if choose_prepared else None)
    return rows


def compare(rows, before, contract):
    for name in contract["named"]:
        current, old = rows[name], before[name]
        if not (current["original"] == old["original"] and old["prepared"] is None
                and current["prepared"]["plan"] == current["original"]["plan"]
                and current["prepared"]["curves"] <= current["original"]["curves"]
                and current["prepared"]["quotes"] == 1):
            return False
    control, candidate = (rows["seeded"][arm] for arm in ("original", "prepared"))
    return (
        rows["seeded"]["original"] == before["seeded"]["original"] and before["seeded"]["prepared"] is None
        and candidate["cases"] == candidate["matched"] == candidate["same_outcome"] == candidate["candidate_quotes"] == contract["trials"]
        and candidate["targets"] == control["targets"] and candidate["worse"] == 0
        and control["candidate_quotes"] - candidate["candidate_quotes"] >= contract["minimum_removed"]
        and rows["irrelevant-cheap"]["prepared"]["curves"] < rows["irrelevant-cheap"]["original"]["curves"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
