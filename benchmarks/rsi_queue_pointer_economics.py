"""Check queue payload offload against the bill of both affected services."""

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

SUITE = "queue-payload-reference-total-cost"
PROTOCOL = "rsi/queue-pointer-economics-protocol-v1.json"
HARNESS = "benchmarks/rsi_queue_pointer_economics.py"
PRICE = "784cdfa:pricing/catalog.json"
AS_OF = "2026-12-02"


def inputs(name):
    document = dict(messages=2000000, payload=65000, meta=100, deliveries=1,
                    write_objects=2000000, retention=5, background={}, as_of=AS_OF)
    if name in {"existing", "retried", "paid-reads", "unknown-read-position", "small-existing"}:
        document.update(write_objects=0, retention=0)
    if name == "retried":
        document["deliveries"] = 10
    elif name == "paid-reads":
        document["background"] = {"standard_class_b": 10000000}
    elif name == "unknown-read-position":
        document["background"] = {"standard_class_b": None}
    elif name == "sized-retention":
        document.update(messages=1000000, write_objects=1000000, retention=12)
    elif name in {"small-existing", "small-fresh"}:
        document["payload"] = 63900
    elif name == "unknown-writes":
        document["write_objects"] = None
    elif name == "stale":
        document["as_of"] = "2027-12-02"
    elif name == "changed-demand":
        document["replacement_messages"] = 1999999
    return document


def show(value):
    return None if value is None else format(Decimal(value).normalize(), "f")


def queue_charge(operations):
    return max(0, operations - 1000000) * Fraction(".4") / 1000000


def old_queue_delta(document):
    chunks = ceil(Fraction(document["payload"] + document["meta"], 64000))
    volume = document["messages"] * (2 + document["deliveries"])
    return show(fraction_to_decimal(queue_charge(volume) - queue_charge(volume * chunks)))


def fraction_to_decimal(value):
    return Decimal(value.numerator) / Decimal(value.denominator)


def sample(name, compare, profiles):
    document = inputs(name)
    verdict = None
    if compare is not None:
        try:
            output = compare(document, profiles)["scenarios"]["expected"]
        except ValueError as error:
            verdict = str(error)
        else:
            optional = output["conditional_delta"]
            verdict = [show(output["baseline"]["total"]), show(output["candidate"]["total"]),
                       show(output["delta"]), output["direction"]]
            verdict.append(None if optional is None else [show(optional["low"]), show(optional["high"]),
                                                         optional["direction"]])
    return dict(queue_only=old_queue_delta(document), combined=verdict)


def reference(document):
    clients, tries = document["messages"], document["deliveries"]
    volume = clients * (2 + tries)
    chunks = ceil(Fraction(document["payload"] + document["meta"], 64000))
    shared = document["background"]

    def storage_rate(after):
        storage = shared.get("standard_storage_gb_month", 0) + (document["retention"] if after else 0)
        writes = shared.get("standard_class_a", 0) + (document["write_objects"] if after else 0)
        reads = shared.get("standard_class_b", 0) + (clients * tries if after else 0)
        return (ceil(max(0, storage - 10)) * Fraction(".015")
                + ceil(Fraction(max(0, writes - 1000000), 1000000)) * Fraction("4.50")
                + ceil(Fraction(max(0, reads - 10000000), 1000000)) * Fraction(".36"))

    return queue_charge(volume * chunks) + storage_rate(False), queue_charge(volume) + storage_rate(True)


def generated(trials, compare, profiles):
    rng = Random(178271)
    matched = misleading = 0
    targets = []
    for _ in range(trials):
        document = inputs("new")
        volume = rng.randrange(200000, 5000000)
        document.update(messages=volume, payload=rng.choice((65000, 127899, 63900)), deliveries=rng.randrange(1, 7),
                        write_objects=rng.choice((0, volume)), retention=rng.randrange(16),
                        background={"standard_class_a": rng.randrange(0, 2500000, 500000),
                                    "standard_class_b": rng.randrange(0, 14000000, 2000000),
                                    "standard_storage_gb_month": rng.randrange(15)})
        left, right = reference(document)
        targets.append([str(left), str(right)])
        misleading += Decimal(old_queue_delta(document)) < 0 and right >= left
        if compare:
            outcome = compare(document, profiles)["scenarios"]["expected"]
            matched += (Fraction(outcome["baseline"]["total"]) == left
                        and Fraction(outcome["candidate"]["total"]) == right
                        and Fraction(outcome["delta"]) == right - left)
    return dict(cases=trials, matched=matched, misleading=misleading,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.queue_pointer_counterfactual import compare_pointer
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.queue_pointer_counterfactual":
            raise
        compare_pointer = None
    profiles = prices(decode_json(read_git(ROOT, "show", PRICE)))
    rows = {name: sample(name, compare_pointer, profiles) for name in contract["expected"]}
    rows["seeded"] = generated(contract["trials"], compare_pointer, profiles)
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name]["combined"] == value and baseline[name]["combined"] is None
                and rows[name]["queue_only"] == baseline[name]["queue_only"]
                for name, value in contract["expected"].items())
            and rows["fresh"]["queue_only"] == rows["existing"]["queue_only"] == "-2.4"
            and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"]
            and row["misleading"] == old["misleading"] >= contract["minimum_misleading"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
