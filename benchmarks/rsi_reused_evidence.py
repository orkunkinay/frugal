"""Verify runtime accounting when more than one lesson uses the same report."""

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
from scripts import rsi

PROTOCOL = "rsi/reused-evidence-protocol-v1.json"
HARNESS = "benchmarks/rsi_reused_evidence.py"


def evaluate(name):
    if name == "edited-duration":
        with TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            path = root / "rsi/evidence/local.json"
            path.parent.mkdir(parents=True)
            content = b'{"version":1,"suite":"test","passed":true,"candidate_dirty":false,"elapsed_ms":10}'
            path.write_bytes(content)
            decision = dict(status="accepted", suite="test", evidence="rsi/evidence/local.json",
                            evidence_sha256=hashlib.sha256(content).hexdigest(), experiment_elapsed_ms=12)
            state = dict(version=1, hypotheses={"saved": decision})
            with patch("scripts.rsi.ROOT", new=root):
                return rsi.audit(state), dict(version=1, checked=1, issues={"saved": "decision-mismatch"}, pass_=False)

    left = dict(status="accepted", experiment_elapsed_ms=10, evidence_sha256="a" * 64)
    right = dict(status="rejected", experiment_elapsed_ms=10, evidence_sha256="a" * 64)
    if name == "conflicting-durations":
        right["experiment_elapsed_ms"] = 11
    if name == "missing-duplicate-time":
        right.pop("experiment_elapsed_ms")
    if name == "zero-duration":
        left["experiment_elapsed_ms"] = right["experiment_elapsed_ms"] = 0
    if name == "distinct-artifacts":
        right["evidence_sha256"] = "b" * 64
    if name == "legacy-no-hash":
        left.pop("evidence_sha256")
        right.pop("evidence_sha256")
    state = dict(version=1, hypotheses={"first": left, "second": right})
    observed = rsi.summary(state)
    target = dict(version=1, counts={"accepted": 1, "rejected": 1, "inconclusive": 0, "queued": 0},
                  recorded_runs=1, recorded_elapsed_ms="10", missing_elapsed=0, reused_decisions=1)
    if name == "conflicting-durations":
        target.update(recorded_runs=0, recorded_elapsed_ms=None, missing_elapsed=1, conflicting_durations=1)
    if name == "zero-duration":
        target["recorded_elapsed_ms"] = "0"
    if name in {"distinct-artifacts", "legacy-no-hash"}:
        target.pop("reused_decisions")
        target.update(recorded_runs=2, recorded_elapsed_ms="20")
    return observed, target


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
    names = load(ROOT / PROTOCOL)["suites"]["reused-evidence-time"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        observed, target = evaluate(name)
        rows[name] = dict(observed=observed, expected=target)
    passed = None if args.baseline_only else all(as_json(row["observed"]) == as_json(row["expected"]) for row in rows.values())
    print(as_json(dict(version=1, suite="reused-evidence-time", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
