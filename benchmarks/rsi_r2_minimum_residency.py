"""Compare Infrequent Access lifetime commitments with identical live footprints."""

from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import read_git, run
from engine.cost import prices, quote
from engine.data import as_json, decimal_bound, decode_json

SUITE = "r2-infrequent-object-residency"
PROTOCOL = "rsi/r2-minimum-residency-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_minimum_residency.py"
PRICE = "6a19f96e09dff6fa7dbff89ee5609d0cb1a72a6c:pricing/catalog.json"
GB = 10**9


def cohort(count, size, days, closed=True):
    return dict(count=count, bytes_each=size, days=days, closed=closed)


def document(cohorts):
    return dict(version=1, scope="example", cohorts=cohorts)


def cases(name):
    records = {
        "steady": [cohort(1, 100 * GB, 30)],
        "rotation": [cohort(1, 100 * GB, 1)] * 30,
        "early": [cohort(1000, GB, 5)],
        "long": [cohort(1, GB, 31)],
        "open": [cohort(2, GB, 5, False), cohort(1, GB, 2)],
        "open-long": [cohort(1, GB, 40, False)],
        "empty": [],
        "zero-bytes": [cohort(1, 0, 0, False)],
        "closed-zero-days": [cohort(1, GB, 0)],
        "fractional": [cohort(1, "0.5", 1)],
        "bad-closed": [cohort(1, GB, 1, 1)],
    }
    return document(records[name])


def charged(profiles, storage):
    rate = {"asset/infrequent_storage_gb_month": dict(unit="GB-month", value=storage)}
    return format(quote(profiles, {"asset": "cloudflare-r2"}, rate, "USD", "2026-12-02")["modeled_total"].normalize(), "f")


def footprint(name):
    if name not in {"steady", "rotation"}:
        return None
    spans = [(0, 30)] if name == "steady" else [(day, day + 1) for day in range(30)]
    values = [sum(100 * GB for start, stop in spans if start <= day < stop) for day in range(30)]
    return sha256(as_json(values).encode()).hexdigest()


def summarize(report):
    return [report["standard"]["minimum_byte_days"], report["infrequent_access"]["minimum_byte_days"],
            report["additional_byte_days"]["low"], report["additional_byte_days"]["high"],
            report["standard"]["gb_months"] is not None]


def sample(name, engine, profiles):
    doc = cases(name)
    estimated = None
    if name in {"steady", "rotation", "early"}:
        seen = sum(row["count"] * row["bytes_each"] * row["days"] for row in doc["cohorts"])
        estimated = charged(profiles, decimal_bound(Fraction(seen, 30 * GB), upper=True))
    row = dict(calendar=footprint(name), footprint_charge=estimated, result=None, commitment_charge=None)
    if engine is not None:
        try:
            report = engine(doc)
        except ValueError as error:
            row["result"] = str(error)
        else:
            row["result"] = summarize(report)
            if name in {"steady", "rotation", "early"}:
                row["commitment_charge"] = charged(profiles, report["infrequent_access"]["gb_months"])
    return row


def generated(trials, engine):
    random = Random(9247)
    controls, passed = [], 0
    for _ in range(trials):
        rows = [cohort(random.randint(1, 4), random.randrange(1, 10), random.randint(1, 50), random.choice((True, False)))
                for _ in range(random.randrange(1, 6))]
        standard = infrequent = lower = upper = 0
        for row in rows:
            for _ in range(row["count"]):
                for day in range(51):
                    live = day < row["days"]
                    committed = live or day < 30
                    standard += row["bytes_each"] if live else 0
                    infrequent += row["bytes_each"] if committed else 0
                    if committed and not live:
                        upper += row["bytes_each"]
                        if row["closed"]:
                            lower += row["bytes_each"]
        exact = all(row["closed"] for row in rows)
        target = [standard, infrequent, lower, upper, exact]
        controls.append(target)
        if engine:
            out = engine(document(rows))
            quantity = Fraction(infrequent, 30 * GB)
            expected = decimal_bound(quantity, upper=True) if exact else decimal_bound(quantity)
            key = "gb_months" if exact else "gb_months_floor"
            passed += summarize(out) == target and out["infrequent_access"][key] == expected
    return dict(cases=trials, matched=passed, target=sha256(as_json(controls).encode()).hexdigest())


def measure(contract):
    try:
        from engine.r2_lifetimes import lifetime_storage
    except ModuleNotFoundError as error:
        if error.name != "engine.r2_lifetimes":
            raise
        lifetime_storage = None
    profiles = prices(decode_json(read_git(ROOT, "show", PRICE)))
    rows = {name: sample(name, lifetime_storage, profiles) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"], lifetime_storage)
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(old_row["result"] is None and all(rows[name][key] == old_row[key]
                    for key in ("calendar", "footprint_charge")) for name, old_row in baseline.items() if name != "seeded")
            and all(rows[name]["result"] == value for name, value in contract["expected"].items())
            and all(rows[name]["commitment_charge"] == value for name, value in contract["charges"].items())
            and rows["steady"]["calendar"] == rows["rotation"]["calendar"]
            and rows["steady"]["footprint_charge"] == rows["rotation"]["footprint_charge"] == "1"
            and row["cases"] == row["matched"] == contract["trials"] and row["target"] == old["target"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
