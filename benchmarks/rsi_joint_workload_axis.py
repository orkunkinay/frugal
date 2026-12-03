"""Price multiple resources from one demand variable in the ordinary workload CLI."""

import inspect
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices
from engine.data import as_json, load
from engine.matched_affine import exact_sweep_workloads

SUITE = "price-joint-workload-axis"
PROTOCOL = "rsi/joint-workload-axis-protocol-v1.json"
HARNESS = "benchmarks/rsi_joint_workload_axis.py"
INPUTS = tuple(f"examples/d1-index-sweep/{item}.json" for item in ("full", "partial", "shared-usage"))
VARIABLE = "archive_batches"
DATE = "2026-12-03"


def index_workload(*, joint=True):
    before, after, common = [load(ROOT / path) for path in INPUTS]
    if joint:
        common["usage"]["worker/d1_rows_written"]["value"] = 49000000
        for document, per_row in ((before, 2), (after, 1)):
            document["variables"]["write_rows_per_insert"] = dict(value=per_row, evidence="assumed",
                                                                  source="Local archived insert measurement")
            document["terms"][1]["expression"] = f"2 * {VARIABLE} * write_rows_per_insert"
            document["metrics"]["archived_inserts"] = dict(unit="count", expression=f"2 * {VARIABLE}")
    return before, after, common


def credit_fixture(*, rounded=False):
    def tariff(**fields):
        return dict(unit="count", tiers=[dict(up_to=None, price=1)], credit_eligible=True, **fields)

    pricing = {"primary": dict(currency="USD", fixed=0, credit=5, retrieved=DATE,
                               sources=["https://example.invalid/test"],
                               meters={"reads": tariff(), "writes": tariff(**({"billing_increment": 4} if rounded else {})),
                                       "other": tariff()})}

    def workload(multiplier):
        formulas = {"app/reads": VARIABLE, "app/writes": f"{multiplier} * {VARIABLE}", "app/other": "1"}
        return dict(version=1, scope="illustrative-credit", workload="credit-pool", currency="USD", coverage="complete",
                    accounts={"app": "primary"}, variables={VARIABLE: dict(value=0, evidence="assumed", source="Fixture")},
                    metrics={"archive": dict(unit="count", expression=VARIABLE)},
                    terms=[dict(meter=meter, expression=expression, unit="count", source="Fixture")
                           for meter, expression in formulas.items()])

    return workload(1), workload(2), None, pricing


def summary(result):
    return dict(bands=[[band["first"], band["last"], band["direction"]] for band in result["bands"]],
                blockers=[result["pricing"][name]["blockers"] for name in ("baseline", "candidate")],
                evaluations=result["evaluations"], meter_evaluations=result.get("meter_evaluations"))


def cli(before, after, common, demand, last):
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        documents = dict(before=before, after=after, common=common,
                         axis=dict(version=1, mode="exact", joint=True, variable=VARIABLE, first=0, last=last))
        for name, data in documents.items():
            (folder / name).write_text(as_json(data), encoding="utf-8")
        command = [sys.executable, str(ROOT / "scripts/frugal.py"), "compare-workloads", str(folder / "before"),
                   str(folder / "after"), "--as-of", DATE, "--sweep", str(folder / "axis"),
                   "--shared-usage", str(folder / "common")]
        for key in demand:
            command.extend(("--demand", key))
        return summary(json.loads(subprocess.check_output(command, timeout=15)))


def measure(contract):
    supported = "joint" in inspect.signature(exact_sweep_workloads).parameters
    book = prices(load(ROOT / "pricing/catalog.json"))
    rows = {}
    for name in contract["scenarios"]:
        if not supported and name != "legacy":
            rows[name] = None
            continue
        before, after, common = index_workload(joint=name != "single")
        demand = ["archive", "archived_inserts"] if name != "single" else ["archive"]
        last, tariffs, date = 1000000, book, DATE
        if name in ("credit", "rounded"):
            before, after, common, tariffs = credit_fixture(rounded=name == "rounded")
            demand, last = ["archive"], 10
        elif name == "stale":
            date = "2027-03-01"
        elif name == "partial":
            after["coverage"] = "partial"
        elif name == "mismatch":
            after["metrics"]["archived_inserts"]["expression"] = f"3 * {VARIABLE}"
        elif name == "unknown-common":
            common["usage"]["worker/d1_rows_written"]["value"] = None
        elif name == "cli":
            rows[name] = cli(before, after, common, demand, last)
            continue
        options = {} if name == "legacy" else {"joint": True}
        try:
            result = exact_sweep_workloads(before, after, tariffs, demand, VARIABLE, 0, last, date,
                                           shared_usage=common, **options)
        except ValueError as error:
            rows[name] = dict(error=str(error))
        else:
            rows[name] = summary(result)
    return rows


def compare(rows, reference, contract):
    if rows["legacy"] != reference["legacy"] or rows["legacy"] != contract["legacy"]:
        return False
    for name, expected in contract["expected"].items():
        row = rows[name]
        if reference[name] is not None:
            return False
        if "error" in expected:
            if row != expected:
                return False
        elif (row["bands"] != expected["bands"] or row["blockers"] != expected["blockers"]
              or type(row["evaluations"]) is not int or type(row["meter_evaluations"]) is not int
              or not 0 <= row["evaluations"] <= expected["max_evaluations"]
              or not 0 <= row["meter_evaluations"] <= expected["max_meter_evaluations"]
              or (not any(expected["blockers"]) and not (row["evaluations"] and row["meter_evaluations"]))):
            return False
    return rows["cli"] == rows["d1"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
