"""Measure default catalog reads on both monetary and resource-only paths."""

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

from engine.data import as_json, load
from scripts import frugal

PROTOCOL = "rsi/optional-pricebook-protocol-v1.json"
HARNESS = "benchmarks/rsi_optional_pricebook.py"
CATALOG = ROOT / "pricing/catalog.json"
NO_CATALOG = {"measured-pass", "measured-failure", "measured-cost", "meter-only-forecast", "unavailable-catalog"}


def args_for(name, folder):
    date = ["--as-of", "2026-11-30"]
    if name == "projected-policy":
        return ["check", "examples/frugal.json", "examples/workload.json", "--kind", "projected", *date]
    if name == "priced-forecast":
        return ["forecast", "examples/series.json", *date]
    if name == "meter-only-forecast":
        series = load(ROOT / "examples/series.json")
        series.pop("accounts")
        path = folder / "series.json"
        path.write_text(as_json(series))
        return ["forecast", str(path), *date]
    use_cost = name == "measured-cost"
    snapshot = dict(version=1, scope="test", source="fixture", coverage="complete",
                    usage={"requests": {"unit": "count", "value": 100 if name == "measured-failure" else 10}})
    if use_cost:
        snapshot["cost"] = {"currency": "USD", "value": 4}
    snapshot_file, policy_file = folder / "snapshot.json", folder / "policy.json"
    snapshot_file.write_text(as_json(snapshot))
    policy_file.write_text(as_json(dict(version=1, scope="test", constraints=[
        dict(id="limit", metric="cost" if use_cost else "requests", unit="USD" if use_cost else "count", op="max", limit=20)])))
    overrides = ["--pricing", str(CATALOG)] if name == "explicit-override" else []
    return ["check", str(policy_file), str(snapshot_file), "--kind", "measured", *date, *overrides]


def evaluate(name):
    reads = 0
    def tracked(path):
        nonlocal reads
        if Path(path) == CATALOG:
            reads += 1
            if name == "unavailable-catalog":
                raise FileNotFoundError("controlled unavailable catalog")
        return load(path)

    with TemporaryDirectory() as directory:
        args = frugal.cli().parse_args(args_for(name, Path(directory)))
        with patch("scripts.frugal.load", new=tracked):
            try:
                result, status = frugal.run(args)
            except FileNotFoundError:
                result, status = {"error": "unavailable catalog"}, 2
    return dict(reads=reads, code=status, digest=hashlib.sha256(as_json(result).encode()).hexdigest())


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
    names = load(ROOT / PROTOCOL)["suites"]["unpriced-paths"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/unpriced-paths-baseline.json")["rows"]
        passed = all(row["reads"] == (0 if name in NO_CATALOG else baseline[name]["reads"])
                     and all(row[field] == baseline["measured-pass" if name == "unavailable-catalog" else name][field]
                             for field in ("code", "digest"))
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite="unpriced-paths", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
