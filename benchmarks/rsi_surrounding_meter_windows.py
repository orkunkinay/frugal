"""Test whether surrounding finalized windows constrain a smaller target."""

from copy import deepcopy
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_meter_window_bounds import METER, manifest, window
from engine.data import as_json
from engine.reconciliation import reconcile

SUITE = "surrounding-window-meter-evidence"
PROTOCOL = "rsi/surrounding-window-protocol-v1.json"
HARNESS = "benchmarks/rsi_surrounding_meter_windows.py"
INPUTS = ("benchmarks/rsi_meter_window_bounds.py",)
TARGET, CONTEXT = window(1, 3), window(0, 4)
SHAPE = [(0, 4, 80), (0, 1, 10), (3, 4, 20)]
SCENARIOS = {
    "enclosing-exact": SHAPE,
    "enclosing-upper": SHAPE[:1],
    "mixed-bounds": [(0, 4, 80), (0, 1, 10), (1, 2, 30)],
    "crossing-exact": [(0, 3, 60), (0, 1, 10), (1, 4, 70), (3, 4, 20)],
    "outside-only": SHAPE[1:],
    "outside-conflict": [(0, 1, 10), (0, 1, 12), (1, 3, 20)],
    "isolated-future-conflict": [(3, 4, 1), (3, 4, 2), (1, 2, 8)],
    "outside-another-scope": [*SHAPE, (-1, 5, 300), (0, 1, 110), (3, 4, 120)],
    "inside-only": [(1, 2, 20), (2, 3, 30)],
    "one-sided-zero": [(0, 2, 0), (2, 3, 10)],
    "bad-envelope": SHAPE,
    "legacy-exact": [(1, 3, 20), *SHAPE],
    "legacy-sum": [(1, 2, 20), (2, 3, 30), *SHAPE],
}


def document(fragments):
    data = manifest(fragments)
    data["window"] = TARGET
    data["required"][METER]["aggregation"] = "intervals"
    return data


def fraction(value):
    return None if value is None else str(Fraction(value))


def result(report):
    meter = report["meters"][METER]
    bounds = meter["bounds"] or {}
    return [meter["status"], fraction(bounds.get("low")), fraction(bounds.get("high"))]


def observe(name):
    original = document(SCENARIOS[name])
    if name == "outside-another-scope":
        original["snapshots"][4]["scope"] = "wrong-account"
        original["snapshots"][5]["complete"] = False
    if name.startswith("legacy-"):
        original["required"][METER]["aggregation"] = name.removeprefix("legacy-")
    data = deepcopy(original)
    data["required"][METER]["context_window"] = window(2, 4) if name == "bad-envelope" else CONTEXT
    saved = deepcopy(data)
    ordinary = reconcile(original)
    prior = sha256(as_json(ordinary).encode()).hexdigest()
    try:
        overlay = reconcile(data)
    except ValueError as error:
        return dict(ordinary=prior, error=str(error), unchanged=data == saved)
    meter = overlay["meters"][METER]
    return dict(ordinary=prior, digest=sha256(as_json(overlay).encode()).hexdigest(), error=None, unchanged=data == saved,
                status=meter["status"], exact=fraction(meter["value"]), bounds=result(overlay) if "bounds" in meter else None,
                context=meter.get("context_window"), coverage=overlay["coverage"], excluded=meter["excluded"])


def oracle(fragments):
    if not any(left < 3 and right > 1 for left, right, _ in fragments):
        return ["unavailable", None, None]
    limits = [min((amount for a, b, amount in fragments if a <= point < b), default=None) for point in range(4)]
    feasible = [sum(points[1:3]) for points in product(*(range((limit or 0) + 1) for limit in limits))
                if all(sum(points[start:end]) == amount for start, end, amount in fragments)]
    if not feasible:
        return ["conflict", None, None]
    low, high = min(feasible), max(feasible) if None not in limits[1:3] else None
    return ["matched" if low == high else "bounded", str(low), None if high is None else str(high)]


def measure(contract):
    rows = {name: observe(name) for name in contract["scenarios"] if name != "seeded"}
    random = Random(152)
    compared = correct = supported = 0
    for _ in range(contract["seeded_trials"]):
        actual = [random.randrange(4) for _ in range(4)]
        spans = random.choices([(a, b) for a in range(4) for b in range(a + 1, 5)], k=random.randint(2, 8))
        fragments = [(start, end, sum(actual[start:end])) for start, end in spans]
        if random.randrange(3) == 0:
            start, end, amount = fragments[-1]
            fragments[-1] = (start, end, amount + random.randrange(1, 3))
        expected = oracle(fragments)
        data = document(fragments)
        data["required"][METER]["context_window"] = CONTEXT
        report = reconcile(data)
        correct += result(report) == expected
        supported += "context_window" in report["meters"][METER]
        compared += 1
    rows["seeded"] = dict(trials=compared, correct=correct, supported=supported)
    return rows


def compare(rows, baseline, contract):
    for name, row in rows.items():
        if name == "seeded":
            if not (row["trials"] == row["correct"] == row["supported"] == contract["seeded_trials"]
                    and baseline[name]["supported"] == 0):
                return False
            continue
        if not (row["ordinary"] == baseline[name]["ordinary"] and row["unchanged"] is True
                and row["error"] == contract["errors"].get(name)):
            return False
        if name in contract["errors"]:
            continue
        if name in contract["unchanged"]:
            if row["digest"] != baseline[name]["digest"] or row["digest"] != row["ordinary"]:
                return False
            continue
        expected = contract["targets"][name]
        if not (row["bounds"] == expected and row["status"] == expected[0] and row["context"] == contract["context"]
                and row["exact"] == (expected[1] if expected[0] == "matched" else None)
                and row["coverage"] == ("complete" if expected[0] == "matched" else "partial")
                and baseline[name]["context"] is None):
            return False
    return rows["outside-another-scope"]["excluded"] == contract["excluded"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
