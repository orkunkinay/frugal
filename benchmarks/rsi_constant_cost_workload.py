"""Compare a fixed-cost architecture at the same demand as a metered one."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine.matched_affine import exact_sweep_workloads

SUITE = "constant-cost-workload-axis"
PROTOCOL = "rsi/constant-cost-workload-axis-protocol-v1.json"
HARNESS = "benchmarks/rsi_constant_cost_workload.py"
DATE = "2026-12-03"
RATES = {
    name: dict(fixed=fee, currency="USD", retrieved=DATE, sources=["https://example.invalid/test"],
               meters={
                   "visits": dict(unit="count", tiers=[dict(up_to=None, price=1)]),
                   "packets": dict(unit="count", tiers=[dict(up_to=None, price=1)], billing_increment=4),
               })
    for name, fee in (("static", 5), ("lean", 3), ("metered", 0))
}


def workload(profile, *, expression=None, meter="visits"):
    return dict(version=1, scope="illustrative-fixed-cost", workload="serve-site", coverage="complete", currency="USD",
                accounts={"host": profile}, variables={"visits": dict(value=0, evidence="assumed", source="Fixture")},
                metrics={"sessions": dict(unit="count", expression="visits")},
                terms=([dict(meter=f"host/{meter}", unit="count", expression=expression, source="Fixture")]
                       if expression is not None else []))


def summary(output):
    return dict(bands=[[band["first"], band["last"], band["direction"]] for band in output["bands"]],
                blockers=[output["pricing"][key]["blockers"] for key in ("baseline", "candidate")],
                meters=[output["pricing"][key]["meters"] for key in ("baseline", "candidate")],
                evaluations=output["evaluations"], meter_evaluations=output["meter_evaluations"])


def run_cli(first, second, options):
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        documents = dict(first=first, second=second, prices=dict(version=1, profiles=RATES), axis=options)
        for name, value in documents.items():
            (folder / name).write_text(as_json(value), encoding="utf-8")
        result = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), "compare-workloads",
                                 str(folder / "first"), str(folder / "second"), "--sweep", str(folder / "axis"),
                                 "--pricing", str(folder / "prices"), "--demand", "sessions", "--as-of", DATE],
                                capture_output=True, text=True, timeout=15)
        if result.returncode == 0:
            return summary(json.loads(result.stdout))
        if result.returncode == 2 and "joint demand requires 1–16 varying meters per workload" in result.stderr:
            return {"error": "joint demand requires 1–16 varying meters per workload"}
        raise ValueError("unexpected exact comparison command result")


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        first, second = workload("static"), workload("metered", expression="visits")
        last, date = 10, DATE
        if name == "reverse":
            first, second = second, first
        elif name == "both-fixed":
            second, last = workload("lean"), 10**12
        elif name == "unknown-fixed":
            first["required_meters"] = {"host/visits": "count"}
        elif name == "rounded-fixed":
            first = workload("metered", expression="1", meter="packets")
        elif name == "stale":
            date = "2027-03-01"
        elif name == "partial":
            first["coverage"] = "partial"
        elif name == "cli":
            rows[name] = run_cli(first, second, dict(version=1, mode="exact", joint=True,
                                                     variable="visits", first=0, last=last))
            continue
        try:
            output = exact_sweep_workloads(first, second, RATES, "sessions", "visits", 0, last, date,
                                           joint=name != "legacy")
        except ValueError as error:
            rows[name] = dict(error=str(error))
        else:
            rows[name] = summary(output)
    return rows


def compare(rows, before, contract):
    for name, expected in contract["expected"].items():
        if (before[name] != contract["prior"] or rows[name].keys() != expected.keys()
                or any(rows[name][key] != value for key, value in expected.items()
                       if key not in ("evaluations", "meter_evaluations"))
                or any(type(rows[name][key]) is not int or not 0 <= rows[name][key] <= expected[key]
                       for key in ("evaluations", "meter_evaluations"))):
            return False
    return rows["legacy"] == before["legacy"] == contract["legacy"] and rows["forward"] == rows["cli"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
