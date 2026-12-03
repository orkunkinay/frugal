"""Check whether shared credit can change across explicit model brackets."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_interaction_screening import DATE, profile, rate, workload
from engine import model
from engine.data import as_json
from engine.interaction_screen import suggest_pairs

SUITE = "inactive-credit-pool-screening"
PROTOCOL = "rsi/inactive-credit-pool-protocol-v1.json"
HARNESS = "benchmarks/rsi_inactive_shared_credit.py"
INPUTS = ("benchmarks/rsi_interaction_screening.py",)


def fixture(name):
    charge = rate(credit_eligible=True)
    credit = {"complete-below": 20, "complete-above": 4, "touch-upper-edge": 14,
              "touch-lower-edge": 6, "partial-below": 20, "partial-above": 4,
              "unknown-required": 20, "rounded-lower": 7, "unknown-rate": 20}.get(name, 10)
    terms = [("team/one", "left"), ("team/two", "right")]
    book = {"pool": profile(credit=credit, meters={"one": dict(charge), "two": dict(charge), "fixed": dict(charge)})}
    if name in {"known-background", "ineligible-background"}:
        terms.append(("team/fixed", "5"))
        book["pool"]["meters"]["fixed"]["credit_eligible"] = name == "known-background"
    if name == "rounded-lower":
        book["pool"]["meters"]["one"]["billing_increment"] = 2
        book["pool"]["meters"]["two"]["billing_increment"] = 2
    if name == "equation-retained":
        terms = [("team/one", "left * right"), ("team/two", "0")]
        book["pool"]["credit"] = 100
    if name == "unknown-rate":
        terms.append(("team/unregistered", "1"))
    data = workload(terms, ("left", "right"), {"team": "pool"})
    if name.startswith("partial-"):
        data["coverage"] = "partial"
    if name == "unknown-required":
        data["required_meters"] = {"team/fixed": "count"}
    return data, book


def report(data, book):
    default = suggest_pairs(data, book, DATE)
    calls = []
    def forbidden(*args, **kwargs):
        calls.append(None)
        raise AssertionError("structural screening cannot run ordinary scenario prices")
    with patch.object(model, "quote", forbidden):
        narrowed = suggest_pairs(data, book, DATE, prune_inactive=True)
    return dict(default=[row["reasons"] for row in default["pairs"]],
                reasons=[row["reasons"] for row in narrowed["pairs"]],
                inactive=narrowed.get("inactive_credit_pools"), quote_calls=len(calls))


def generated(trials):
    rng = Random(1973547)
    targets = []
    exact = inactive = wrongly_omitted = before = 0
    for _ in range(trials):
        low = rng.randrange(1, 7)
        high = rng.randrange(7, 13)
        credit = rng.randrange(2, 29)
        data, book = fixture("crossing")
        partial = bool(rng.randrange(2))
        data["coverage"] = "partial" if partial else "complete"
        for entry in data["variables"].values():
            entry.update(sensitivity=[low, high], value=(low + high) // 2)
        book["pool"]["credit"] = credit
        should_prune = credit <= 2 * low or (not partial and credit >= 2 * high)
        targets.append([low, high, credit, partial, should_prune])
        observed = report(data, book)
        if observed["inactive"] is None:
            before += len(observed["reasons"])
            continue
        gone = not observed["reasons"]
        inactive += gone
        exact += gone == should_prune and observed["inactive"] == int(should_prune)
        # For partial scope, hidden common usage can push the same curve across credit.
        for other in range(credit + 1) if partial else (0,):
            charge_at = lambda a, b: max(0, a + b + other - credit)
            interaction = charge_at(high, high) - charge_at(high, low) - charge_at(low, high) + charge_at(low, low)
            if gone and interaction:
                wrongly_omitted += 1
                break
    return dict(cases=trials, exact=exact, inactive=inactive, wrong=wrongly_omitted, prior=before,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    rows = {name: report(*fixture(name)) for name in contract["expected"]}
    rows["seeded"] = generated(contract["trials"])
    return rows


def compare(rows, baseline, contract):
    if not all(rows[name] == dict(default=baseline[name]["default"], reasons=wanted[0], inactive=wanted[1], quote_calls=0)
               and baseline[name]["inactive"] is None for name, wanted in contract["expected"].items()):
        return False
    seed, old = rows["seeded"], baseline["seeded"]
    return (seed["cases"] == seed["exact"] == old["cases"] == old["prior"] == contract["trials"]
            and seed["targets"] == old["targets"] and seed["wrong"] == 0
            and seed["inactive"] >= contract["minimum_inactive"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
