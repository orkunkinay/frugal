"""Validate measured per-unit policies with exact positive denominators."""

from fractions import Fraction
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, decode_json
from engine.measurement import measurement
from engine.policy import check

SUITE = "bounded-measured-unit-policy"
PROTOCOL = "rsi/bounded-unit-policy-protocol-v1.json"
HARNESS = "benchmarks/rsi_bounded_unit_policy.py"
DATE = "2026-12-03"


def inputs(low=1, high=3, denominator=5, limit="0.6", *, op="max"):
    data = dict(version=1, kind="measured", scope="fixture", source="controlled replay", coverage="partial",
                usage={"work": dict(unit="count", value=None), "arrivals": dict(unit="count", value=denominator)},
                usage_bounds={"work": dict(low=low, high=high)})
    rule = dict(id="work-per-arrival", metric="work", unit="count", op=op, limit=limit,
                per=dict(metric="arrivals", unit="count"), allow_bounded=True)
    return data, dict(version=1, scope="fixture", constraints=[rule])


def fixture(name):
    if name == "proof-of-violation":
        return inputs(limit="0.19")
    if name == "uncertain":
        return inputs(limit="0.59")
    if name == "known-lower":
        return inputs(2, None, 4, "0.4")
    if name == "unknown-upper":
        return inputs(2, None, 4, "0.5")
    if name == "repeating-boundary":
        return inputs(1, 1, 3, "0." + "3" * 30)
    if name == "min-pass":
        return inputs(limit="0.2", op="min")
    if name == "min-violation":
        return inputs(limit="0.61", op="min")
    document, policy = inputs()
    rule = policy["constraints"][0]
    if name == "zero-denominator":
        document["usage"]["arrivals"]["value"] = 0
    elif name == "bounded-denominator":
        document["usage"]["arrivals"]["value"] = None
        document["usage_bounds"]["arrivals"] = dict(low=5, high=7)
    elif name == "wrong-unit":
        rule["per"]["unit"] = "GB"
    elif name == "reserve":
        rule.update(limit="0.65", reserve="0.05")
    elif name in {"active-exception", "expired-exception"}:
        rule["limit"] = "0.50"
        policy["exceptions"] = {rule["id"]: {"approval": "reviewed-increase", "reason": "controlled fixture",
                                 "expires": DATE if name == "active-exception" else "2026-12-02", "bound": "0.6"}}
    elif name == "ordinary-no-opt-in":
        rule.pop("allow_bounded")
    elif name == "ordinary-exact":
        rule.pop("allow_bounded")
        document["usage"]["work"]["value"] = 3
        document.pop("usage_bounds")
    elif name == "absolute-bound":
        rule.pop("per")
        rule["limit"] = 3
    elif name == "unsupported-regression":
        rule["op"] = "max_increase"
    return document, policy


def compact(result):
    row = result["checks"][0]
    return decode_json(as_json([row["status"], row.get("bounds"), row["approval"]]).encode())


def evaluate(document, policy):
    try:
        return compact(check(policy, measurement(document), as_of=DATE))
    except ValueError:
        return "invalid"


def seeded(trials):
    random = Random(684872)
    exact = invalid = pass_count = 0
    for _ in range(trials):
        low, high, denominator = random.randint(0, 20), random.randint(21, 60), random.randint(1, 60)
        limit = f"{random.randint(0, 3)}.{random.randint(0, 99):02d}"
        op = random.choice(["max", "min"])
        actual = evaluate(*inputs(low, high, denominator, limit, op=op))
        left, right, cap = Fraction(low, denominator), Fraction(high, denominator), Fraction(limit)
        if op == "min":
            expected = "pass" if left >= cap else "violation" if right < cap else "unknown"
        else:
            expected = "pass" if right <= cap else "violation" if left > cap else "unknown"
        invalid += actual == "invalid"
        pass_count += expected == "pass"
        exact += actual != "invalid" and actual[0] == expected
    return dict(trials=trials, exact=exact, invalid=invalid, pass_count=pass_count)


def invoke(document, policy):
    with TemporaryDirectory(prefix="frugal-bounded-unit-") as folder:
        measurement_path, policy_path = Path(folder) / "measurement.json", Path(folder) / "policy.json"
        measurement_path.write_text(as_json(document), encoding="utf-8")
        policy_path.write_text(as_json(policy), encoding="utf-8")
        completed = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), "check", str(policy_path),
                                    str(measurement_path), "--kind", "measured", "--as-of", DATE],
                                   capture_output=True, timeout=10)
    return [completed.returncode, compact(decode_json(completed.stdout)) if completed.returncode == 0 else None]


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        if name == "seeded":
            rows[name] = seeded(contract["trials"])
        else:
            rows[name] = (invoke if name == "cli" else evaluate)(*fixture(name))
    return rows


def compare(rows, baseline, contract):
    return (all(rows[name] == target for name, target in contract["expected"].items())
            and all(rows[name] == baseline[name] for name in contract["unchanged"])
            and baseline["pass"] == "invalid" and baseline["cli"] == [2, None]
            and rows["seeded"] == dict(baseline["seeded"], exact=contract["trials"], invalid=0)
            and baseline["seeded"]["invalid"] == contract["trials"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
