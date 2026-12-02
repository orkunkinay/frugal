"""Compare additive meter inference against exact disjoint coverage and a small oracle."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.reconciliation import reconcile

SUITE = "overlapping-meter-window-bounds"
PROTOCOL = "rsi/meter-window-bounds-protocol-v1.json"
HARNESS = "benchmarks/rsi_meter_window_bounds.py"
SCOPE = "local-account"
METER = "app/requests"
START = datetime(2026, 10, 1, tzinfo=timezone.utc)


def stamp(position):
    return (START + timedelta(hours=position)).isoformat(timespec="seconds").replace("+00:00", "Z")


def window(left=0, right=4):
    return dict(start=stamp(left), end=stamp(right))


def reading(i, left, right, value):
    return dict(id=f"slice-{i:02}", scope=SCOPE, complete=True, kind="observability", window=window(left, right),
                usage={METER: dict(unit="count", value=value)})


def manifest(fragments, hours=4):
    return dict(version=1, scope=SCOPE, window=window(0, hours),
                required={METER: dict(kind="observability", unit="count", aggregation="sum")},
                snapshots=[reading(i, *item) for i, item in enumerate(fragments)])


FIXTURES = {
    "disjoint": [(0, 2, 30), (2, 4, 50)],
    "overlap-exact": [(0, 3, 30), (1, 4, 50), (1, 3, 20)],
    "overlap-bounds": [(0, 3, 30), (1, 4, 50)],
    "gap": [(0, 1, 5), (3, 4, 7)],
    "duplicate": [(0, 4, 20), (0, 4, 20)],
    "cycle": [(0, 4, 60), (0, 3, 30), (1, 4, 50), (1, 3, 10)],
    "impossible-subwindow": [(0, 4, 9), (1, 3, 12)],
    "zero-collapse": [(0, 3, 0), (1, 4, 0)],
    "partial-zero": [(0, 2, 0)],
    "scope": [(0, 3, 30), (1, 4, 50), (1, 3, 20), (1, 3, 20), (1, 3, 20), (1, 3, None), (1, 3, 20), (-1, 5, 90)],
    "no-match": [(0, 4, 0)],
    "fractional": [(0, 3, "0.3"), (1, 4, "0.7"), (1, 3, "0.2")],
    "precision": [(0, 3, "10000000000000000000000000000.000000000000000000000000000001"),
                  (1, 4, "0.000000000000000000000000000002"), (1, 3, "0.000000000000000000000000000001")],
}


def case(name):
    doc = manifest(FIXTURES[name])
    snapshots = doc["snapshots"]
    if name == "scope":
        snapshots[2]["scope"] = "different-account"
        snapshots[3]["kind"] = "billing"
        snapshots[4]["usage"][METER]["unit"] = "byte"
        snapshots[6]["complete"] = False
    elif name == "no-match":
        snapshots[0]["complete"] = False
    return doc


def oracle(fragments):
    """Enumerate four independent nonnegative increments, including interval gaps."""
    limits = [min((value for start, end, value in fragments if start <= i < end), default=None) for i in range(4)]
    candidates = [sum(points) for points in product(*(range((limit or 0) + 1) for limit in limits))
                  if all(sum(points[start:end]) == value for start, end, value in fragments)]
    if not candidates:
        return ["conflict", None, None]
    low, high = min(candidates), max(candidates) if None not in limits else None
    return ["matched" if low == high else "bounded", str(low), None if high is None else str(high)]


def fraction(value):
    return None if value is None else str(Fraction(value))


def solve(document):
    candidate = deepcopy(document)
    for item in candidate["required"].values():
        item["aggregation"] = "intervals"
    try:
        return reconcile(candidate)
    except ValueError:
        return None


def extract(report, meter=METER):
    if report is None:
        return None
    row = report["meters"][meter]
    bounds = row["bounds"] or {}
    return [row["status"], fraction(bounds.get("low")), fraction(bounds.get("high"))]


def observe(document):
    saved = deepcopy(document)
    ordinary = reconcile(document)
    report = solve(document)
    row = report["meters"][METER] if report is not None else {}
    return dict(ordinary=sha256(as_json(ordinary).encode()).hexdigest(),
                sum_status=ordinary["meters"][METER]["status"], value=extract(report), unchanged=document == saved,
                coverage=report["coverage"] if report else None, exact_value=fraction(row.get("value")),
                sources=row.get("sources"), excluded=row.get("excluded"))


def measure(contract):
    rows = {name: observe(case(name)) for name in contract["scenarios"] if name not in {"seeded", "max-meters"}}
    random = Random(503)
    trials = passed = feasible = 0
    for _ in range(contract["seeded_trials"]):
        actual = [random.randrange(4) for _ in range(4)]
        spans = random.choices([(a, b) for a in range(4) for b in range(a + 1, 5)], k=random.randint(2, 7))
        fragments = [(start, end, sum(actual[start:end])) for start, end in spans]
        if random.randrange(3) == 0:
            start, end, amount = fragments[-1]
            fragments[-1] = (start, end, amount + random.randrange(1, 3))
        expected = oracle(fragments)
        feasible += expected[0] != "conflict"
        result = extract(solve(manifest(fragments)))
        trials += result is not None
        passed += result == expected
    rows["seeded"] = dict(trials=trials, passed=passed, feasible=feasible)
    document = manifest([(i, i + 1, 1) for i in range(40)], hours=40)
    names = [METER, *(f"app/work-{index:02}" for index in range(99))]
    for name in names[1:]:
        document["required"][name] = deepcopy(document["required"][METER])
        for snapshot in document["snapshots"]:
            snapshot["usage"][name] = deepcopy(snapshot["usage"][METER])
    report = solve(document)
    rows["max-meters"] = dict(available=report is not None, count=0 if report is None else len(report["meters"]),
                             correct=report is not None and all(extract(report, key) == ["matched", "40", "40"] for key in names))
    return rows


def compare(rows, baseline, contract):
    expected = contract["targets"]
    controls = all(row["ordinary"] == baseline[key]["ordinary"] and row["sum_status"] == baseline[key]["sum_status"]
                   and baseline[key]["value"] is None and row["unchanged"] is True and row["value"] == expected[key]
                   and row["coverage"] == ("complete" if expected[key][0] == "matched" else "partial")
                   and row["exact_value"] == (expected[key][1] if expected[key][0] == "matched" else None)
                   for key, row in rows.items() if key in expected)
    return (controls and rows["scope"]["sources"] == contract["scope_sources"]
            and rows["scope"]["excluded"] == contract["scope_excluded"]
            and rows["seeded"]["feasible"] == baseline["seeded"]["feasible"]
            and rows["seeded"]["trials"] == rows["seeded"]["passed"] == contract["seeded_trials"]
            and baseline["seeded"]["trials"] == baseline["seeded"]["passed"] == 0
            and rows["max-meters"] == {"available": True, "count": 100, "correct": True}
            and baseline["max-meters"]["available"] is False)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
