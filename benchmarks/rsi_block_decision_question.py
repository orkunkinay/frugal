"""Test a minimal question for deciding between two rounded monthly bills."""

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "decision-aware-billing-block-evidence"
PROTOCOL = "rsi/block-decision-question-protocol-v1.json"
HARNESS = "benchmarks/rsi_block_decision_question.py"


def tariffs(block, charge, allowance=0):
    return dict(unit="count", included=allowance, billing_increment=block,
                tiers=[dict(up_to=None, price=charge, per=block)])


def compare_input(block, charge, initial, changed, outside, effort=0, *, allowance=0):
    return dict(version=1, meter=tariffs(block, charge, allowance), baseline=initial, candidate=changed,
                independent_delta=outside, evidence_effort=effort, currency="USD")


def fixture(name):
    inputs = compare_input(1000000, 9, 0, 1000, "-4.85")
    if name == "expensive-evidence":
        inputs["evidence_effort"] = "4.15"
    elif name == "cheap-evidence":
        inputs["evidence_effort"] = "4.149999999999999999999999999999"
    elif name == "reverse":
        inputs.update(baseline=1000, candidate=0, independent_delta="4.85")
    elif name == "whole-block":
        inputs.update(candidate=1000000)
    elif name == "whole-plus-partial":
        inputs.update(candidate=1001000, independent_delta="-13.85")
    elif name == "weak-dominance":
        inputs["independent_delta"] = "-9"
    elif name == "equal":
        inputs.update(candidate=0, independent_delta=0)
    elif name == "credit-coupled":
        inputs["meter"]["credit_eligible"] = True
        inputs["active_credit"] = 5
    elif name == "out-of-allowance":
        inputs = compare_input(10, 4, 12, 13, -2, allowance=5)
    elif name == "inside-allowance":
        inputs = compare_input(10, 4, 0, 1, -2, allowance=5)
    elif name == "tiered":
        inputs["meter"]["tiers"] = [dict(up_to=1000000, price=0), *inputs["meter"]["tiers"]]
    elif name == "invalid-effort":
        inputs["evidence_effort"] = -1
    return inputs


def output(candidate, data):
    if candidate is None:
        return None
    try:
        return candidate(data)
    except ValueError as error:
        return {"error": str(error)}


def generated(trials, candidate):
    rng = Random(98869)
    trials_checked = correct = decisions = requested = raw_required = 0
    targets = []
    for index in range(trials):
        block = rng.randrange(2, 11)
        charge = rng.randrange(2, 11)
        allowance = rng.randrange(5)
        a = allowance + rng.randrange(1, 21)
        b = a + rng.randrange(1, block * 3 + 1)
        if index % 2:
            a, b = b, a
        sign = 1 if a < b else -1
        ideal = -sign * ((abs(b - a) // block) * charge + Fraction(charge, 2))
        outside = ideal if index % 4 else ideal + sign * charge
        effort = 0 if index % 5 else charge
        report = output(candidate, compare_input(block, charge, a, b, str(Decimal(outside.numerator) /
                                             Decimal(outside.denominator)), effort, allowance=allowance))
        positions = (Fraction(n, 2) for n in range(8 * block + 1))
        measurements = []
        for common in positions:
            lower = min(a, b) + common - allowance
            headroom = ceil(lower / block) * block - lower
            delta = outside + charge * (ceil((b + common - allowance) / block)
                                        - ceil((a + common - allowance) / block))
            measurements.append((headroom, delta))
        possible = [delta for _, delta in measurements]
        low, high = min(possible), max(possible)
        gain = min(-low, high) if low < 0 < high else 0
        ask = gain > effort
        raw_required += ask
        targets.append([str(low), str(high), str(gain), ask])
        trials_checked += len(measurements)
        if report is None:
            continue
        got = report.get("query")
        requested += got is not None
        good = (Fraction(report["low"]) == low and Fraction(report["high"]) == high
                and Fraction(report["worst_case_gain_ceiling"]) == gain and ask == bool(got))
        if got:
            good = good and got["base_variant"] == ("baseline" if a < b else "candidate") and all(
                delta == Fraction(got["if_enough"] if headroom >= Fraction(got["minimum_headroom"]) else got["if_short"])
                for headroom, delta in measurements)
            decisions += good
        correct += good
    return dict(cases=trials, correct=correct, exact_queries=decisions, requested=requested,
                raw_required=raw_required, positions=trials_checked,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.billing_block_question import decide
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.billing_block_question":
            raise
        decide = None
    rows = {name: output(decide, fixture(name)) for name in contract["expected"]}
    rows["generated"] = generated(contract["trials"], decide)
    return rows


def compare(rows, baseline, contract):
    for key, expected in contract["expected"].items():
        actual = rows[key]
        if baseline[key] is not None:
            return False
        if actual is not None and "error" not in actual:
            query = actual["query"]
            actual = [str(value) for value in (actual["low"], actual["high"], actual["worst_case_gain_ceiling"])]
            actual.append(None if query is None else [
                query["base_variant"], *[str(query[key]) for key in ("minimum_headroom", "if_enough", "if_short")]
            ])
        if actual != expected:
            return False
    row, old = rows["generated"], baseline["generated"]
    return (row["cases"] == row["correct"] == contract["trials"]
            and row["positions"] == old["positions"] and row["targets"] == old["targets"]
            and row["raw_required"] == old["raw_required"] == row["requested"] == row["exact_queries"]
            and row["exact_queries"] >= contract["minimum_questions"] and old["requested"] == 0)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
