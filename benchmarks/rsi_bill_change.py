"""Evaluate separation of invoice changes into usage and tariff contributions."""

from copy import deepcopy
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

SUITE = "bill-change-attribution"
PROTOCOL = "rsi/bill-change-protocol-v1.json"
HARNESS = "benchmarks/rsi_bill_change.py"
KEYS = ("edge/requests", "edge/transfer")
LINEAR = ((0, 0, ((0, 1, 2), (0, 1, 1))), (0, 0, ((0, 1, 3), (0, 1, 1))))


def sample(period, values):
    month, following = (("09", "10"), ("10", "11"))[period]
    return dict(version=1, kind="measured", source="synthetic settled counters", scope="same-account-set",
                coverage="complete", price_at=f"2026-{month}-15", accounts={"edge": ("prior", "current")[period]},
                window=dict(start=f"2026-{month}-01T00:00:00Z", end=f"2026-{following}-01T00:00:00Z"),
                usage={key: dict(unit="units", value=value) for key, value in zip(KEYS, values)})


def make(before, after, tariffs):
    document = dict(version=1, currency="USD", baseline=sample(0, before), candidate=sample(1, after))
    profiles = {}
    for name, month, (fixed, credit, meters) in zip(("prior", "current"), ("09", "10"), tariffs):
        rates = {}
        for key, (included, block, price) in zip(KEYS, meters):
            rates[key.split("/")[1]] = dict(unit="units", included=included, billing_increment=block,
                                            credit_eligible=True, tiers=[dict(up_to=None, price=price, per=block)])
        profiles[name] = dict(currency="USD", fixed=fixed, credit=credit, retrieved=f"2026-{month}-01",
                              valid_days=30, sources=["Synthetic tariff"], meters=rates)
    return document, profiles


def plain_quote(values, tariff):
    fixed, credit, meters = tariff
    eligible = sum(price * ceil(Fraction(max(0, value - included), block))
                   for value, (included, block, price) in zip(values, meters))
    return Fraction(fixed + max(0, eligible - credit))


def target(before, after, tariffs):
    old_first = plain_quote(before, tariffs[0])
    old_last = plain_quote(after, tariffs[0])
    new_first = plain_quote(before, tariffs[1])
    new_last = plain_quote(after, tariffs[1])
    by_usage = (old_last - old_first + new_last - new_first) / 2
    by_tariff = new_last - old_first - by_usage
    return dict(totals=list(map(str, (old_first, old_last, new_first, new_last))),
                components=dict(delta=str(new_last - old_first), usage=str(by_usage), tariff=str(by_tariff),
                                interaction=str((new_last - new_first) - (old_last - old_first))))


def evaluate(document, profiles):
    try:
        from engine.bill_change import attribute_bill_change
    except ModuleNotFoundError as error:
        if error.name != "engine.bill_change":
            raise
        return None
    result = attribute_bill_change(document, profiles)
    observed = result.get("invoice")
    actual = dict(status=result["status"], blockers=result["blockers"],
                  invoice=None if not observed else [str(Fraction(observed["delta"])),
                           None if observed["unexplained"] is None else str(Fraction(observed["unexplained"]))])
    if result.get("invoice_blocker"):
        actual["invoice_blocker"] = result["invoice_blocker"]
    if result["status"] == "comparable":
        actual["totals"] = [str(Fraction(result["quotes"][name])) for name in
                            ("previous", "candidate_usage", "candidate_tariff", "current")]
        actual["components"] = {name: str(Fraction(value)) for name, value in result["components"].items()}
    return actual


def fixture(name):
    before, after, tariffs = (10, 0), (20, 0), LINEAR
    if name == "direction":
        before, after = (10, 0), (0, 10)
        tariffs = LINEAR[0], (0, 0, ((0, 1, 1), (0, 1, 6)))
    if name == "fixed-credit":
        before = after = (4, 3)
        tariffs = (5, 4, ((0, 3, 7), (0, 1, 5))), (12, 10, ((2, 2, 6), (0, 1, 4)))
    if name == "usage-only":
        tariffs = LINEAR[0], LINEAR[0]
    doc, profiles = make(before, after, tariffs)
    old, new = doc["baseline"], doc["candidate"]
    if name in {"invoice", "unpriced-cross"}:
        old["cost"] = dict(currency="USD", value=21)
        new["cost"] = dict(currency="USD", value=67)
    if name == "unpriced-cross":
        profiles["prior"]["meters"]["requests"]["tiers"][0]["up_to"] = 15
    if name == "partial":
        new["coverage"] = "partial"
    if name == "meter-missing":
        new["usage"].pop(KEYS[0])
    if name == "counter-null":
        new["usage"][KEYS[0]]["value"] = None
    if name == "scope":
        old["scope"] = "other-account-set"
    if name == "window":
        new["window"]["start"] = "2026-09-20T00:00:00Z"
    if name == "date":
        old["price_at"] = "2026-08-14"
    if name == "stale":
        profiles["prior"]["retrieved"] = "2026-08-01"
    if name == "unit":
        new["usage"][KEYS[0]]["unit"] = "GB"
    if name == "account":
        new["accounts"] = dict(unrelated="current")
    if name == "invoice-currency":
        old["cost"] = dict(currency="GBP", value=20)
        new["cost"] = dict(currency="USD", value=60)
    return doc, profiles, target(before, after, tariffs)


def generated(trials):
    rng = Random(86432)
    expected, match, naive_difference, shared_credit = [], 0, 0, 0
    for _ in range(trials):
        before, after = (tuple(rng.randrange(60) for _ in KEYS) for _ in (0, 1))
        tariffs = tuple((rng.randrange(15), rng.randrange(30),
                         tuple((rng.randrange(30), rng.randrange(1, 8), rng.randrange(1, 10))
                               for _ in KEYS)) for _ in (0, 1))
        doc, profiles = make(before, after, tariffs)
        goal = target(before, after, tariffs)
        result = evaluate(doc, profiles)
        match += result is not None and all(result.get(key) == item for key, item in goal.items())
        naive = Fraction(goal["totals"][1]) - Fraction(goal["totals"][0])
        naive_difference += Fraction(goal["components"]["usage"]) != naive
        shared_credit += all(tariff[1] > 0 for tariff in tariffs)
        expected.append(goal)
    return dict(cases=trials, matched=match, naive_differs=naive_difference, shared_credit=shared_credit,
                oracle=sha256(as_json(expected).encode()).hexdigest())


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        if name == "seeded":
            rows[name] = generated(contract["trials"])
            continue
        doc, profiles, goal = fixture(name)
        before_doc, before_profiles = deepcopy(doc), deepcopy(profiles)
        result = evaluate(doc, profiles)
        rows[name] = dict(observed=result, oracle=goal, unchanged=doc == before_doc and profiles == before_profiles)
    return rows


def compare(rows, baseline, contract):
    seed, prior = rows["seeded"], baseline["seeded"]
    if (seed["matched"] != contract["trials"] or seed["naive_differs"] < contract["minimum_order_sensitive"]
            or prior["matched"] != 0 or dict(seed, matched=0) != prior):
        return False
    for name, expected in contract["expected"].items():
        row, old = rows[name], baseline[name]
        result = row["observed"]
        if old["observed"] is not None or row["oracle"] != old["oracle"] or not row["unchanged"]:
            return False
        if result is None or any(result.get(key) != item for key, item in expected.items()):
            return False
        if result["status"] == "comparable":
            if any(result[key] != item for key, item in old["oracle"].items()):
                return False
        elif "components" in result:
            return False
    return Fraction(rows["direction"]["observed"]["components"]["usage"]) > 0


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
