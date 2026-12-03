"""Verify rounded-rate comparisons through the engine and both local entry points."""

import inspect
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.affine_crossover import compare_meter_demand
from engine.cost import prices
from engine.data import as_json, load
from engine.matched_affine import exact_sweep_workloads

SUITE = "price-rounded-workload-axis"
PROTOCOL = "rsi/rounded-workload-axis-protocol-v1.json"
HARNESS = "benchmarks/rsi_rounded_workload_axis.py"
DATE = "2026-12-03"
METER = "assets/standard_class_a"


def arm(slope, buckets):
    return dict(coverage="complete", accounts={"assets": "cloudflare-r2"},
                variable_meter=dict(meter=METER, unit="count", offset=1000000, per_demand=slope),
                fixed_usage={"assets/buckets": dict(unit="count", value=buckets)})


def direct():
    return dict(version=1, scope="illustrative-r2-account", currency="USD",
                demand=dict(unit="count", first=0, last=10**12), baseline=arm(2, 100000), candidate=arm(1, 100010))


def workload(slope, buckets):
    return dict(version=1, scope="illustrative-r2-account", workload="object-maintenance",
                currency="USD", coverage="complete", accounts={"assets": "cloudflare-r2"},
                variables={"jobs": dict(value=0, evidence="assumed", source="Fictional jobs")},
                metrics={"jobs": dict(unit="count", expression="jobs")},
                terms=[dict(meter=METER, unit="count", expression=f"1000000 + {slope} * jobs", source="Assumed attempts"),
                       dict(meter="assets/buckets", unit="count", expression=str(buckets), source="Assumed inventory")])


def report(output):
    return dict(bands=[[band["first"], band["last"], band["direction"]] for band in output["bands"]],
                blockers=[output["pricing"][name]["blockers"] for name in ("baseline", "candidate")],
                segments=output.get("segments"), unresolved=output.get("unresolved_points"),
                evaluations=output["evaluations"])


def cli(mode, spec, before, after):
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        axis = dict(version=1, mode="exact", rounding_segments=16, variable="jobs", first=0, last=10**12)
        for name, data in dict(axis=axis, before=before, after=after, request=spec).items():
            (folder / name).write_text(as_json(data), encoding="utf-8")
        command = [sys.executable, str(ROOT / "scripts/frugal.py")]
        if mode == "direct-cli":
            command += ["compare-meter-demand", str(folder / "request"), "--rounding-segments", "16"]
        else:
            command += ["compare-workloads", str(folder / "before"), str(folder / "after"), "--demand", "jobs",
                        "--sweep", str(folder / "axis")]
        return report(json.loads(subprocess.check_output(command + ["--as-of", DATE], timeout=15)))


def measure(contract):
    book = prices(load(ROOT / "pricing/catalog.json"))
    supported = "rounding_segments" in inspect.signature(compare_meter_demand).parameters
    rows = {}
    for name in contract["scenarios"]:
        if not supported and name != "default":
            rows[name] = None
            continue
        spec, before, after = direct(), workload(2, 100000), workload(1, 100010)
        options, date = {"rounding_segments": 16}, DATE
        try:
            if name in ("direct-cli", "sweep-cli"):
                rows[name] = cli(name, spec, before, after)
                continue
            if name == "sweep":
                result = exact_sweep_workloads(before, after, book, "jobs", "jobs", 0, 10**12, date, **options)
            elif name == "joint":
                result = exact_sweep_workloads(before, after, book, "jobs", "jobs", 0, 10**12, date, joint=True, **options)
            else:
                if name == "default":
                    options = {}
                elif name == "zero-budget":
                    options = {"rounding_segments": 0}
                elif name == "stale":
                    date = "2027-03-01"
                elif name == "missing":
                    spec["candidate"]["fixed_usage"]["assets/buckets"]["value"] = None
                elif name == "bad-budget":
                    options = {"rounding_segments": 1025}
                result = compare_meter_demand(spec, book, date, **options)
        except ValueError as error:
            rows[name] = dict(error=str(error))
        else:
            rows[name] = report(result)
    return rows


def compare(rows, reference, contract):
    full = rows["direct"]
    return (rows["default"] == reference["default"] == contract["default"]
            and all(value is None for name, value in reference.items() if name != "default")
            and all(rows[name] == full for name in ("direct-cli", "sweep", "sweep-cli"))
            and all(rows[name] == expected for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
