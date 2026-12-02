"""Check which additional usage windows determine the target across feasible traffic."""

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
from benchmarks.rsi_meter_window_bounds import METER, case, manifest, window
from benchmarks.rsi_surrounding_meter_windows import CONTEXT, document
from engine.data import as_json
from engine.reconciliation import reconcile

SUITE = "identifying-meter-export-window"
PROTOCOL = "rsi/identifying-meter-window-protocol-v1.json"
HARNESS = "benchmarks/rsi_identifying_meter_windows.py"
INPUTS = ("benchmarks/rsi_meter_window_bounds.py", "benchmarks/rsi_surrounding_meter_windows.py")


def options(**windows):
    return {name: dict(window=window(left, right), effort=effort) for name, (left, right, effort) in windows.items()}


def fixture(name):
    if name == "surrounding":
        data = document([(0, 4, 80), (0, 1, 10)])
        data["required"][METER]["context_window"] = CONTEXT
        requested = options(future=(3, 4, 1), target=(1, 3, 2), start=(0, 1, 0))
    elif name == "outside-only":
        data = document([(0, 1, 10), (3, 4, 20)])
        data["required"][METER]["context_window"] = CONTEXT
        requested = options(target=(1, 3, 1))
    elif name == "without-evidence":
        data = manifest([])
        requested = options(target=(0, 4, 3), half=(0, 2, 1))
    else:
        aliases = {"overlap": "overlap-bounds", "exact": "overlap-exact", "conflict": "cycle",
                   "no-bridge": "overlap-bounds", "invalid-option": "overlap-bounds",
                   "outside-window": "overlap-bounds", "legacy-sum": "overlap-bounds", "no-options": "overlap-bounds"}
        data = case(aliases.get(name, name))
        requested = options(left=(0, 1, 1), right=(3, 4, 1), overlap=(1, 3, ".5"),
                            target=(0, 4, 3), narrow=(0, 2, 0), redundant=(0, 3, 0))
        if name == "gap":
            requested = options(missing=(1, 3, 1), target=(0, 4, 2), wrong=(0, 2, 0))
        elif name == "no-bridge":
            requested = options(cheap=(0, 2, 0), duplicate=(0, 3, 0))
        elif name == "invalid-option":
            requested = options(invalid=(0, 4, -1))
        elif name == "outside-window":
            requested = options(outside=(-1, 3, 0))
        elif name == "no-options":
            requested = None
    data["required"][METER]["aggregation"] = "sum" if name == "legacy-sum" else "intervals"
    return data, requested


def observe(name):
    data, requested = fixture(name)
    ordinary = reconcile(data)
    doc = deepcopy(data)
    if requested is not None:
        doc["required"][METER]["candidate_windows"] = requested
    saved = deepcopy(doc)
    before = sha256(as_json(ordinary).encode()).hexdigest()
    try:
        result = reconcile(doc)
    except ValueError as error:
        return dict(before=before, error=str(error), unchanged=doc == saved)
    row = result["meters"][METER]
    windows = row.pop("identifying_windows", None)
    same = before == sha256(as_json(result).encode()).hexdigest()
    values = None if windows is None else [
        [item["id"], item["coefficient"], str(Fraction(item["offset"])), str(Fraction(item["effort"]))]
        for item in windows
    ]
    return dict(before=before, unchanged=doc == saved, stripped_equal=same, values=values, status=row["status"],
                error=None, windows_unchanged=windows is None or all(item["window"] == requested[item["id"]]["window"]
                                                                      for item in windows))


def seeded_checks(contract):
    random = Random(669)
    spans = [(left, right) for left in range(4) for right in range(left + 1, 5)]
    options_by_id = {f"span-{left}-{right}": (left, right, 0) for left, right in spans}
    hits = proofs = failures = assignments = informative = 0
    for _ in range(contract["seeded_trials"]):
        actual = [random.randrange(3) for _ in range(4)]
        observed = random.choices(spans, k=random.randint(1, 6))
        fragments = [(left, right, sum(actual[left:right])) for left, right in observed]
        data = manifest(fragments)
        data["required"][METER].update(aggregation="intervals", candidate_windows=options(**options_by_id))
        result = reconcile(data)["meters"][METER]
        if "identifying_windows" not in result:
            continue
        hits += 1
        identified = result["identifying_windows"]
        if result["status"] != "bounded":
            failures += bool(identified)
            continue
        informative += 1
        failures += not any(item["id"] == "span-0-4" for item in identified)
        # Include representative values even for unobserved atoms, which can grow without bound.
        feasible = [atoms for atoms in product(range(max(3, max(value for _, _, value in fragments) + 1)), repeat=4)
                    if all(sum(atoms[left:right]) == value for left, right, value in fragments)]
        for reading in identified:
            proofs += 1
            left, right, _ = options_by_id[reading["id"]]
            for atoms in feasible:
                target = reading["coefficient"] * sum(atoms[left:right]) + reading["offset"]
                failures += target != sum(atoms)
                assignments += 1
    return dict(hits=hits, proofs=proofs, failures=failures, assignments=assignments, informative=informative)


def measure(contract):
    rows = {name: observe(name) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = seeded_checks(contract)
    return rows


def compare(rows, baseline, contract):
    seeded = rows["seeded"]
    return (baseline["seeded"]["hits"] == 0 and seeded["hits"] == contract["seeded_trials"]
            and seeded["informative"] >= contract["minimum_informative"] and seeded["proofs"] >= seeded["informative"]
            and seeded["failures"] == 0 and seeded["assignments"] > seeded["proofs"]
            and all(row["unchanged"] is True and row["before"] == baseline[key]["before"]
                    and row["error"] == contract["errors"].get(key)
                    and (key in contract["errors"] or (row["stripped_equal"] is True and row["windows_unchanged"] is True
                         and row["values"] == contract["targets"].get(key) and row["status"] == baseline[key]["status"]))
                    for key, row in rows.items() if key != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
