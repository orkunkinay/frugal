"""Replay projected guardrails with and without a local price catalogue."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cost import quote
from engine.data import as_json, load
from scripts import frugal

SUITE = "meter-only-policy"
PROTOCOL = "rsi/meter-only-policy-protocol-v1.json"
HARNESS = "benchmarks/rsi_meter_only_policy.py"
CATALOG = ROOT / "pricing/catalog.json"


def evaluate(name, *, unavailable=False):
    catalog_reads = 0

    def tracked(path):
        nonlocal catalog_reads
        if Path(path) == CATALOG:
            catalog_reads += 1
            if unavailable:
                raise FileNotFoundError("controlled unavailable catalogue")
        return load(path)

    model = load(ROOT / "examples/workload.json")
    rule = dict(id="growth", metric="edge/requests", unit="count", op="max_increase", limit=0)
    policy = dict(version=1, scope=model["scope"], workload=model["workload"], constraints=[rule])
    baseline = load(ROOT / "examples/workload.json")
    if name == "usage-regression":
        baseline["variables"]["sessions"]["value"] = 50
    if name == "malformed-meter":
        model["terms"][0]["meter"] = "unregistered/requests"
    if name == "unknown-plan":
        model["accounts"]["edge"] = "unpriced-test-plan"
    if name == "cost-only":
        rule.update(metric="cost", unit="USD")
    if name == "cost-denominator":
        rule["per"] = {"metric": "cost", "unit": "USD"}
    if name == "mixed-policy":
        policy["constraints"].append(dict(id="budget", metric="cost", unit="USD", op="max", limit=4))
    if name == "unit-mismatch":
        rule["unit"] = "GB"
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        paths = [folder / name for name in ("policy.json", "candidate.json", "baseline.json")]
        for path, doc in zip(paths, (policy, model, baseline)):
            path.write_text(as_json(doc))
        args = frugal.cli().parse_args([
            "check", str(paths[0]), str(paths[1]), "--baseline", str(paths[2]), "--kind", "projected",
            "--as-of", "2026-11-30", *(["--pricing", str(CATALOG)] if name == "override" else [])])
        with patch("scripts.frugal.load", new=tracked), patch("engine.model.quote", wraps=quote) as calls:
            try:
                result, code = frugal.run(args)
            except FileNotFoundError:
                result, code = {"error": "unavailable catalogue"}, 2
            except KeyError:
                result, code = {"error": "unknown catalogue entry"}, 2
            except ValueError as error:
                result, code = {"error": str(error)}, 2
    return dict(reads=catalog_reads, quotes=calls.call_count, code=code,
                digest=hashlib.sha256(as_json(result).encode()).hexdigest())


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
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    unavailable = {"catalogue-unavailable": "usage-pass", "cost-unavailable": "cost-only"}
    rows = {name: evaluate(unavailable.get(name, name), unavailable=name in unavailable)
            for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["digest"] == baseline[contract["reference"].get(name, name)]["digest"]
                     and [row["reads"], row["quotes"]] == contract["effort"][name]
                     and row["code"] == baseline[contract["reference"].get(name, name)]["code"]
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
