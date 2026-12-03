"""Check exact demand ranges directly from ordinary workload models."""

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

SUITE = "derive-exact-affine-workload-axis"
PROTOCOL = "rsi/exact-workload-axis-protocol-v1.json"
HARNESS = "benchmarks/rsi_exact_workload_axis.py"
EXAMPLES = "examples/d1-index-sweep"
INPUTS = tuple(f"{EXAMPLES}/{name}.json" for name in ("full", "partial", "shared-usage", "exact"))
AXIS = "archive_batches"
DATE = "2026-12-03"


def summary(result):
    return dict(kind=result["kind"], demand=result["demand"], bands=result["bands"], evaluations=result["evaluations"])


def measure(contract):
    if not (ROOT / "engine/matched_affine.py").is_file():
        return dict.fromkeys(contract["scenarios"])
    from engine.affine_crossover import compare_meter_demand
    from engine.matched_affine import exact_sweep_workloads

    pricing = prices(load(ROOT / "pricing/catalog.json"))
    rows = {}
    for name in contract["scenarios"]:
        before, after, common, explicit = [load(ROOT / path) for path in INPUTS]
        after_term = after["terms"][0]
        first, last = 0, 1000000
        if name == "term-split":
            term = after["terms"][0]
            term["expression"] = "archive_reads * archive_batches"
            after["terms"].append(dict(term, expression="active_reads"))
        elif name == "terminating":
            after_term["expression"] = f"(({after_term['expression']}) * 2) / 2"
        elif name == "nonterminating":
            after_term["expression"] += " + archive_batches / 3"
        elif name == "nonlinear":
            after_term["expression"] += " + archive_batches * archive_batches"
        elif name == "second-meter":
            after["terms"][1]["expression"] += " + archive_batches"
        elif name == "precision":
            after_term["expression"] += " + 0.000000000000000000000000000001 * 0.1 * archive_batches"
        elif name == "not-demand":
            before["metrics"]["archive"]["expression"] = after["metrics"]["archive"]["expression"] = "0"
        elif name == "mismatched":
            after["metrics"]["archive"]["expression"] += " + 1"
        elif name == "unit":
            after["metrics"]["archive"]["unit"] = "second"
        elif name == "unknown":
            after["variables"]["archive_reads"]["value"] = None
        elif name == "unknown-common":
            common["usage"]["worker/d1_rows_read"]["value"] = None
        elif name == "shared-default":
            after["variables"][AXIS]["value"] = 95
        elif name == "zero-width":
            last = first
        if name == "cli":
            with TemporaryDirectory() as directory:
                axis = Path(directory) / "axis.json"
                axis.write_text(as_json(dict(version=1, mode="exact", variable=AXIS, first=first, last=last)))
                command = [sys.executable, str(ROOT / "scripts/frugal.py"), "compare-workloads",
                           str(ROOT / INPUTS[0]), str(ROOT / INPUTS[1]), "--demand", "archive",
                           "--shared-usage", str(ROOT / INPUTS[2]), "--as-of", DATE, "--sweep", str(axis)]
                rows[name] = summary(json.loads(subprocess.check_output(command, timeout=15)))
            continue
        as_of = "2027-03-01" if name == "stale" else DATE
        try:
            result = exact_sweep_workloads(before, after, pricing, ["archive"], AXIS, first, last, as_of,
                                           shared_usage=common)
        except ValueError as error:
            rows[name] = dict(error=str(error))
        else:
            rows[name] = summary(result)
            if name in ("ordinary", "term-split", "terminating", "shared-default"):
                explicit["demand"]["unit"] = result["demand"]["unit"]
                rows[name]["explicit_match"] = summary(compare_meter_demand(explicit, pricing, as_of)) == summary(result)
    return rows


def compare(rows, baseline, contract):
    target = contract["expected"]
    return (all(row is None for row in baseline.values())
            and all(rows[name] == dict(target, explicit_match=True) for name in contract["equivalent"])
            and rows["cli"] == target and rows["stale"] == contract["stale"]
            and all(rows[name] == dict(error=error) for name, error in contract["errors"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
