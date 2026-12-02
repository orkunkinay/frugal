"""Compare bounded measured gates with all independently evaluated exact values."""

from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.measurement import measurement
from engine.policy import check

SUITE = "bounded-physical-usage-gates"
PROTOCOL = "rsi/bounded-usage-policy-protocol-v1.json"
HARNESS = "benchmarks/rsi_bounded_usage_policies.py"
METER = "app/transfer"
DAY = "2026-10-20"
FINGERPRINT = sha256(b"fixture output").hexdigest()


def case(*, low=5, high=8, op="max", limit=10, opt=True, reserve=None, exception=None):
    rule = dict(id="meter", metric=METER, unit="count", op=op, limit=limit)
    if opt is not None:
        rule["allow_bounded"] = opt
    if reserve is not None:
        rule["reserve"] = reserve
    policy = dict(version=1, scope="bounded-local", workload="fixed-work", constraints=[rule])
    if exception is not None:
        amount, expires = exception
        policy["exceptions"] = {"meter": dict(bound=amount, expires=expires, approval="reviewed", reason="fixture")}
    raw = dict(version=1, scope="bounded-local", source="local fixture", workload="fixed-work",
               usage={METER: dict(unit="count", value=None)}, usage_bounds={METER: dict(low=low, high=high)})
    return raw, policy


FIXTURES = {
    "cap-pass": {}, "cap-exact-limit": dict(high=10), "cap-straddle": dict(high=12),
    "cap-fail": dict(low=11, high=20), "cap-without-upper": dict(high=None),
    "cap-lower-violation": dict(low=11, high=None), "min-without-upper": dict(low=10, high=None, op="min"),
    "min-fail": dict(low=0, high=6, op="min"), "min-straddle": dict(op="min", high=12),
    "reserve-straddle": dict(high=9, reserve=2),
    "exception-covered": dict(low=9, high=12, exception=(12, DAY)),
    "exception-straddle": dict(low=11, high=14, exception=(12, DAY)),
    "exception-expired": dict(low=11, high=12, exception=(12, "2026-10-19")),
    "precision": dict(low="10.000000000000000000000000000001", high=None),
    "default": dict(opt=None), "opt-out": dict(opt=False), "unit-mismatch": {},
    "missing-results": {}, "verified-results": {},
    "bad-range": dict(low=10, high=5), "empty-low": dict(low=None), "undeclared": {}, "exact-conflict": {},
    "ratio": {}, "regression": dict(op="max_increase"), "cost": {}, "projected": {}, "invalid-option": dict(opt="yes"),
}


def evaluate(raw, policy, name=None):
    original = deepcopy(raw)
    baseline = None
    if name in {"verified-results", "missing-results"}:
        policy["match_outputs"] = ["response"]
        baseline = measurement(dict(raw, output_sha256={"response": FINGERPRINT}))
        if name == "verified-results":
            raw["output_sha256"] = {"response": FINGERPRINT}
        original = deepcopy(raw)
    try:
        sample = measurement(raw)
        if name == "projected":
            sample["kind"] = "projected"
        result = check(policy, sample, baseline, DAY)
    except ValueError as error:
        return dict(error=str(error), unchanged=raw == original)
    row, = result["checks"]
    bounds = row.get("bounds")
    numbers = None if bounds is None else [None if bounds[key] is None else str(Fraction(bounds[key]))
                                          for key in ("low", "high")]
    return dict(error=None, unchanged=raw == original, verdict=[row["status"], result["pass_"], row["approval"]],
                bounds=numbers, exact_missing=row["observed"] is None and row["result"] is None,
                digest=sha256(as_json(result).encode()).hexdigest())


def observe(name):
    raw, policy = case(**FIXTURES[name])
    rule = policy["constraints"][0]
    if name == "unit-mismatch":
        rule["unit"] = "bytes"
    elif name == "undeclared":
        raw["usage_bounds"]["absent"] = raw["usage_bounds"].pop(METER)
    elif name == "exact-conflict":
        raw["usage"][METER]["value"] = 8
    elif name == "ratio":
        rule["per"] = dict(metric="app/sessions", unit="count")
    elif name == "cost":
        rule.update(metric="cost", unit="USD")
    return evaluate(raw, policy, name)


def oracle(raw, policy, low, high, limit):
    policy = deepcopy(policy)
    del policy["constraints"][0]["allow_bounded"]
    comparison = deepcopy(raw)
    del comparison["usage_bounds"]
    outcomes = set()
    for point in range(low, (high if high is not None else max(low, limit + 3)) + 1):
        comparison["usage"][METER]["value"] = point
        row, = check(policy, measurement(comparison), as_of=DAY)["checks"]
        outcomes.add(row["status"])
    if outcomes == {"pass"}:
        return "pass"
    if outcomes.issubset({"pass", "exception"}):
        return "exception"
    return "violation" if outcomes == {"violation"} else "unknown"


def measure(contract):
    rows = {name: observe(name) for name in contract["scenarios"] if name != "seeded"}
    random = Random(456)
    correct = used = 0
    for _ in range(contract["seeded_trials"]):
        low, limit = random.randrange(13), random.randrange(13)
        high = low + random.randrange(8) if random.random() < .7 else None
        op = random.choice(["max", "min"])
        reserve = random.randrange(limit + 1) if op == "max" and random.random() < .4 else None
        exception = (random.randrange(15), random.choice([DAY, "2026-10-19"])) if random.random() < .4 else None
        raw, policy = case(low=low, high=high, limit=limit, op=op, reserve=reserve, exception=exception)
        expected = oracle(raw, policy, low, high, max(limit, exception[0] if exception else 0))
        observed = evaluate(raw, policy)
        used += observed.get("bounds") is not None
        correct += observed["verdict"][0] == expected
    rows["seeded"] = dict(trials=contract["seeded_trials"], correct=correct, used=used)
    return rows


def compare(rows, baseline, contract):
    return (baseline["seeded"]["used"] == 0
            and rows["seeded"]["trials"] == rows["seeded"]["correct"] == rows["seeded"]["used"] == contract["seeded_trials"]
            and all(row["unchanged"] is True and row["error"] == contract["errors"].get(key)
                    and (key in contract["errors"] or (row["verdict"] == contract["outcomes"][key]
                         and row["exact_missing"] is True and (row["bounds"] is None) == (key in contract["unchanged"])
                         and (key not in contract["unchanged"] or row["digest"] == baseline[key]["digest"])))
                    for key, row in rows.items() if key != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
