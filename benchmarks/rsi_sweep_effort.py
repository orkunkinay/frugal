"""Measure duplicate pricing work and report fidelity in matched comparisons."""

import argparse
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter, perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.rsi_round3 import reuse_fixture
from engine.comparison import compare_workloads, sweep_workloads
from engine.data import as_json, load
from engine.model import quote

PROTOCOL = "rsi/sweep-effort-protocol-v1.json"
HARNESS = "benchmarks/rsi_sweep_effort.py"


def workload(name):
    before, after, profiles = reuse_fixture()
    if name == "allowance-and-credit":
        profiles["origin"]["credit"] = "3"
        profiles["origin"]["meters"]["reads"].update(included=100, credit_eligible=True)
    if name == "unknown-meter":
        after["required_meters"] = {"app/other": "count"}
    if name in {"changing-baseline", "mismatched-demand"}:
        for model in (before, after):
            model.setdefault("variables", {})["demand"] = dict(value=1000, evidence="assumed", source="fixture")
            model["metrics"] = {"requests": {"unit": "count", "expression": "demand"}}
            model["terms"][0]["expression"] = model["terms"][0]["expression"].replace("1000", "demand")
            model["scenarios"] = {"growth": {"demand": 1500}, "quiet": {"demand": 400}}
        if name == "mismatched-demand":
            after["scenarios"]["growth"]["demand"] = 1501
        return lambda: compare_workloads(before, after, profiles, "requests", "2026-11-30")
    values = [str(index / 20) for index in range(20)] if name == "maximum-sweep" else ["0", ".4", "1"]
    if name == "short-sweep":
        values = ["0", "1"]
    as_of = "2027-12-01" if name == "stale-prices" else "2026-11-30"
    return lambda: sweep_workloads(before, after, profiles, "requests", "reuse", values, as_of)


def run(execute):
    try:
        return execute()
    except ValueError as error:
        return {"error": str(error)}


def evaluate(name):
    execute = workload(name)
    with patch("engine.model.quote", wraps=quote) as instrument:
        outcome = run(execute)
    samples = []
    for _ in range(11):
        started = perf_counter_ns()
        run(execute)
        samples.append(round((perf_counter_ns() - started) / 1000, 1))
    encoded = as_json(outcome).encode()
    return dict(quotes=instrument.call_count, output_sha256=hashlib.sha256(encoded).hexdigest(),
                error=outcome.get("error"), median_us=median(samples), samples_us=samples)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(pinned)
    names = load(ROOT / PROTOCOL)["suites"]["sweep-effort"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name) for name in names}
    if args.baseline_only:
        assert rows["mismatched-demand"]["error"] == "demand differs or is unavailable in a matched scenario"
        assert all(row["error"] is None for name, row in rows.items() if name != "mismatched-demand")
    else:
        baseline = load(ROOT / "rsi/evidence/sweep-effort-baseline.json")["rows"]
        for name, row in rows.items():
            previous = baseline[name]
            counter_ok = (row["quotes"] == previous["quotes"] if name in {"changing-baseline", "mismatched-demand"}
                          else row["quotes"] < previous["quotes"])
            row["passes"] = counter_ok and row["output_sha256"] == previous["output_sha256"]
    print(as_json(dict(version=1, suite="sweep-effort", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))))


if __name__ == "__main__":
    main()
