"""Check cumulative outcome handoff to the real measured policy gate."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, decode_json
from engine.measurement import measurement
from engine.policy import check

SUITE = "cumulative-outcome-counter-import"
PROTOCOL = "rsi/outcome-counter-import-protocol-v1.json"
HARNESS = "benchmarks/rsi_outcome_counter_import.py"
WINDOW = dict(start="2026-12-01T00:00:00Z", end="2026-12-02T00:00:00Z")


def reading(generation, ok, errors):
    return dict(generation=generation, through=ok + errors, counts={"ok": ok, "errors": errors})


def input_for(name):
    raw = dict(version=1, scope="synthetic-telemetry", source="reviewed-replay", account="app", window=WINDOW,
               outcomes=["ok", "errors"], generations={"process-a": 5}, snapshots=[reading("process-a", 2, 1)])
    if name in {"exact", "out-of-order", "conflict", "decreasing"}:
        raw["snapshots"].append(reading("process-a", 3, 2) if name != "decreasing" else reading("process-a", 5, 0))
    if name == "out-of-order":
        raw["snapshots"].insert(0, reading("process-a", 3, 2))
    if name == "conflict":
        raw["snapshots"].append(reading("process-a", 4, 1))
    if name == "missing-epoch":
        raw["generations"]["process-b"] = 4
    if name == "unknown-close":
        raw["generations"]["process-a"] = None
    if name == "over-closure":
        raw["generations"]["process-a"] = 2
    if name == "undeclared":
        raw["snapshots"][0]["generation"] = "unknown"
    if name == "unexpected-dimension":
        raw["snapshots"][0]["counts"]["private-name"] = 0
    if name == "incorrect-count":
        raw["snapshots"][0]["through"] = 1
    if name == "invalid-number":
        raw["snapshots"][0]["counts"]["ok"] = "0.5"
    if name == "real-zero":
        raw["snapshots"] = []
        raw["generations"]["process-a"] = 0
    return raw


def check_bounds(document):
    outcomes = []
    for limit in (0, 2, 3):
        rule = dict(id="error-cap", metric="app/errors", unit="count", op="max", limit=limit, allow_bounded=True)
        gate = check(dict(version=1, scope=document["scope"], constraints=[rule]), measurement(document))
        outcomes.append(gate["checks"][0]["status"])
    return outcomes


def evaluate(name):
    try:
        from engine.outcome_counters import outcome_measurement
    except ModuleNotFoundError as error:
        if error.name != "engine.outcome_counters":
            raise
        return None
    raw = input_for(name)
    try:
        result = outcome_measurement(raw)
    except ValueError:
        return "invalid"
    if name == "gate":
        return check_bounds(result)
    if name == "cli":
        with TemporaryDirectory(prefix="frugal-outcome-counters-") as folder:
            path = Path(folder) / "source.json"
            path.write_text(as_json(raw), encoding="utf-8")
            completed = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), "import-outcome-counters", str(path)],
                                       capture_output=True, timeout=10, check=True)
        if decode_json(completed.stdout) != result or completed.stderr:
            return "cli-mismatch"
    usage = [result["usage"][f"app/{key}"]["value"] for key in ("ok", "errors")]
    bounds = [result.get("usage_bounds", {}).get(f"app/{key}") for key in ("ok", "errors")]
    return [result["coverage"], usage, bounds, result.get("usage_partitions"), result["diagnostics"]]


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return rows == contract["expected"] and all(value is None for value in baseline.values())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
