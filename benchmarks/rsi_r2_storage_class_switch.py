"""Test Standard and Infrequent Access choices against shared monthly usage."""

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import read_git, run
from engine.cost import prices
from engine.data import as_json, decode_json

SUITE = "r2-class-switch-shared-usage"
PROTOCOL = "rsi/r2-class-switch-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_storage_class_switch.py"
PRICE = "6a19f96e09dff6fa7dbff89ee5609d0cb1a72a6c:pricing/catalog.json"
AS_OF = "2026-12-02"


def fixture(name):
    background, inputs, as_of = {}, dict(storage=1000, writes=1000, reads=0, retrieval="0"), AS_OF
    if name in {"paid-a", "more-standard-storage", "retrieval-tie", "retrieval-edge", "read-block", "unknown", "stale"}:
        background["infrequent_class_a"] = 1
    elif name == "full-a-block":
        background["infrequent_class_a"] = 1000000
    elif name == "full-standard-block":
        background["standard_class_a"] = 2000000
    if name == "more-standard-storage":
        background["standard_storage_gb_month"] = 10
    if name in {"retrieval-tie", "retrieval-edge", "read-block", "changed-demand"}:
        inputs.update(reads=1000, retrieval="485.000000000000000000000001" if name == "retrieval-edge" else "485")
        background["infrequent_class_b"] = 1000000 if name == "read-block" else 1
    if name == "changed-demand":
        inputs["candidate_reads"] = 1001
    if name == "unknown":
        background["infrequent_class_a"] = None
    if name == "stale":
        as_of = "2027-12-02"
    return inputs, background, as_of


def scaled(value):
    return None if value is None else format(value.normalize(), "f")


def sample(name, candidate, profiles):
    inputs, background, date = fixture(name)
    old = scaled(Decimal(inputs["storage"]) * Decimal("-.005"))
    report = None
    if candidate:
        try:
            result = candidate(inputs, background, profiles, date)
        except ValueError as error:
            report = str(error)
        else:
            row = result["scenarios"]["expected"]
            report = [scaled(row["baseline"]["total"]), scaled(row["candidate"]["total"]),
                      scaled(row["delta"]), row["direction"]]
    return dict(storage_only=old, combined=report)


def charge(storage, writes, reads, retrieval, *, infrequent=False):
    if infrequent:
        return (ceil(storage) * Fraction(".01") + ceil(writes / 1000000) * 9
                + ceil(reads / 1000000) * Fraction(".90") + ceil(retrieval) * Fraction(".01"))
    return (ceil(max(0, storage - 10)) * Fraction(".015")
            + ceil(max(0, writes - 1000000) / 1000000) * Fraction("4.50")
            + ceil(max(0, reads - 10000000) / 1000000) * Fraction(".36"))


def reference(inputs, background):
    meter = [Fraction(background.get(name, 0)) for name in (
        "standard_storage_gb_month", "standard_class_a", "standard_class_b",
        "infrequent_storage_gb_month", "infrequent_class_a", "infrequent_class_b", "infrequent_retrieval_gb")]
    delta = [Fraction(inputs[key]) for key in ("storage", "writes", "reads", "retrieval")]
    standard = [value + add for value, add in zip(meter[:3], delta[:3], strict=True)]
    infrequent = [value + add for value, add in zip(meter[3:], delta, strict=True)]
    left = charge(*standard, 0) + charge(*meter[3:], infrequent=True)
    right = charge(*meter[:3], 0) + charge(*infrequent, infrequent=True)
    return left, right


def generated(trials, candidate, profiles):
    random = Random(9663)
    exact = storage_only_wrong = 0
    targets = []
    for _ in range(trials):
        values = dict(storage=random.randrange(25, 1501), writes=random.randrange(1, 10001),
                      reads=random.randrange(12000), retrieval=str(Decimal(random.randrange(10001)) / 10))
        background = dict(standard_storage_gb_month=random.randrange(21),
                          standard_class_a=random.choice((0, 1000000, 2000000, 2000001)),
                          infrequent_class_a=random.choice((0, 1, 1000000, 1000001)),
                          infrequent_class_b=random.choice((0, 1, 1000000, 1000001)))
        left, right = reference(values, background)
        targets.append([str(left), str(right)])
        storage_only_wrong += right >= left
        if candidate:
            result = candidate(values, background, profiles, AS_OF)["scenarios"]["expected"]
            exact += [Fraction(result[side]["total"]) for side in ("baseline", "candidate")] == [left, right]
    return dict(cases=trials, exact=exact, naive_misses=storage_only_wrong,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.r2_class_counterfactual import compare_classes
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.r2_class_counterfactual":
            raise
        compare_classes = None
    profiles = prices(decode_json(read_git(ROOT, "show", PRICE)))
    rows = {name: sample(name, compare_classes, profiles) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"], compare_classes, profiles)
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name]["combined"] == target and baseline[name]["combined"] is None
                and rows[name]["storage_only"] == baseline[name]["storage_only"]
                for name, target in contract["expected"].items())
            and row["cases"] == row["exact"] == contract["trials"] and row["targets"] == old["targets"]
            and row["naive_misses"] == old["naive_misses"] >= contract["minimum_reversals"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
