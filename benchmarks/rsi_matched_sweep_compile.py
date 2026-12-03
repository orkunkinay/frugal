"""Count avoidable whole-bill evaluations at a sweep's first demand sample."""

from hashlib import sha256
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_matched_demand_sweep import AXIS, DATE, EVIDENCE, VALUES, background, workload
from engine import comparison, model
from engine.cost import prices
from engine.data import as_json, load

SUITE = "reuse-first-matched-sweep-sample"
PROTOCOL = "rsi/matched-sweep-compile-protocol-v1.json"
HARNESS = "benchmarks/rsi_matched_sweep_compile.py"
INPUTS = ("benchmarks/rsi_matched_demand_sweep.py", EVIDENCE)


def measure(contract):
    profiles = prices(load(ROOT / "pricing/catalog.json"))
    variants = load(ROOT / EVIDENCE)["rows"]["5"]
    rows = {}
    for name in contract["scenarios"]:
        before = workload(variants["full"]["stage"])
        after = workload(variants["partial"]["stage"], default=95)
        shared = background(before, 25000000000, 50000000, 5)
        mode, points, date = "both", VALUES, DATE
        if name == "two":
            points = VALUES[1:3]
        elif name == "maximum":
            points = tuple(range(0, 1000000, 50000))
        elif name == "unknown":
            shared["usage"]["worker/d1_rows_read"]["value"] = None
        elif name == "stale":
            date = "2027-03-01"
        elif name == "conditional":
            shared["usage"]["worker/d1_rows_read"]["value"] = None
        elif name == "legacy":
            mode = "candidate"
            before["metrics"]["archive"]["expression"] = after["metrics"]["archive"]["expression"] = "0"
        elif name == "mismatch":
            before["metrics"]["archive"]["expression"] = AXIS + " + 1"
        with patch.object(model, "quote", wraps=model.quote) as meter, patch.object(
            comparison, "simulate", wraps=comparison.simulate
        ) as simulation:
            try:
                result = comparison.sweep_workloads(before, after, profiles, "archive", AXIS, points, date,
                                                    shared_usage=shared, apply_to=mode,
                                                    conditional_delta=name == "conditional")
            except ValueError as error:
                result = {"error": str(error)}
        rows[name] = dict(digest=sha256(as_json(result).encode()).hexdigest(), quotes=meter.call_count,
                          samples=len(result.get("points", [])), simulations=simulation.call_count,
                          error=result.get("error"))
    return rows


def compare(rows, baseline, contract):
    return all(row == dict(baseline[name], quotes=baseline[name]["quotes"] - contract["quotes_saved"][name])
               and (not row["samples"] or name == "legacy" or row["quotes"] == 2 * row["samples"])
               for name, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
