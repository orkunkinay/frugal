"""Measure repeated tariff preparation in bounded rounded-price comparisons."""

from hashlib import sha256
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_affine_bill_crossover import arm
from benchmarks.rsi_rounded_crossover_bounds import seeded
from benchmarks.rsi_rounded_crossover_segments import named
from engine import affine_crossover, rounded_crossover
from engine.data import as_json
from engine.marginal import charge_curve

SUITE = "reuse-rounded-pricing-curves"
PROTOCOL = "rsi/rounded-curve-reuse-protocol-v1.json"
HARNESS = "benchmarks/rsi_rounded_curve_reuse.py"
INPUTS = ("benchmarks/rsi_affine_bill_crossover.py", "benchmarks/rsi_rounded_crossover_bounds.py",
          "benchmarks/rsi_rounded_crossover_segments.py", "benchmarks/fixtures/rounded_crossover_bounds.py")


def priced(before, after, first, last, limit):
    builds = checks = 0

    def tracked(rate, allowance):
        nonlocal builds
        builds += 1
        ceiling, after_credit = charge_curve(rate, allowance)

        def handle_credit(credit):
            price, boundaries = after_credit(credit)

            def count(value):
                nonlocal checks
                checks += 1
                return price(value)

            return count, boundaries

        return ceiling, handle_credit

    with patch.object(affine_crossover, "charge_curve", side_effect=tracked), patch.object(
        rounded_crossover, "charge_curve", side_effect=tracked
    ):
        result = rounded_crossover.rounded_ranges(before, after, first, last, limit=limit)
    digest = sha256(as_json(result).encode()).hexdigest()
    return dict(builds=builds, checks=checks, digest=digest)


def measure(contract):
    selected = {name: values[:-1] for name, values in named().items()}
    selected["continuous"] = arm(), arm((None, 2, 1), included=6), 0, 20, 8
    selected["identical"] = arm(billing_increment=4), arm(billing_increment=4), 0, 10**12, 8
    rows = {name: priced(*selected[name]) for name in contract["named"]}
    trials = [priced(*case, contract["budget"]) for case in seeded(contract["seed"], contract["trials"])]
    rows["seeded"] = dict(cases=len(trials), builds=sum(item["builds"] for item in trials),
                          checks=sum(item["checks"] for item in trials),
                          digest=sha256(as_json([item["digest"] for item in trials]).encode()).hexdigest())
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["named"].items():
        now, before = rows[name], baseline[name]
        if (now["digest"] != before["digest"] or now["builds"] != before["builds"] - expected["builds_saved"]
                or now["checks"] > before["checks"] - expected["minimum_checks_saved"]):
            return False
    now, before = rows["seeded"], baseline["seeded"]
    return (now["cases"] == before["cases"] == contract["trials"] and now["digest"] == before["digest"]
            and now["builds"] <= before["builds"] - contract["seeded_minimum_build_saving"]
            and now["checks"] <= before["checks"] - contract["seeded_minimum_check_saving"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
