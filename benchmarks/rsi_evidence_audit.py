"""Check recovery auditing of the persistent Frugal experiment log."""

import argparse
from copy import deepcopy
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

PROTOCOL = "rsi/evidence-audit-protocol-v1.json"
HARNESS = "benchmarks/rsi_evidence_audit.py"
KEY = "focus-scan"
FORECAST = "responsive-forecast"
EXPECTED = {
    "valid-decisions": (2, {}),
    "changed-bytes": (2, {KEY: "checksum-mismatch"}),
    "missing-artifact": (2, {KEY: "unavailable-artifact"}),
    "path-escape": (2, {KEY: "invalid-artifact-path"}),
    "changed-decision": (2, {KEY: "decision-mismatch"}),
    "invalid-hash": (2, {KEY: "invalid-checksum"}),
    "unqueued-evidence": (0, {}),
}


def evaluate(case, baseline_only):
    active = rsi.load_state(ROOT / "rsi/state.json")
    state = deepcopy(active)
    state["hypotheses"] = {key: active["hypotheses"][key] for key in (KEY, FORECAST)}
    with TemporaryDirectory() as directory:
        root = Path(directory)
        for entry in state["hypotheses"].values():
            path = root / entry["evidence"]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((ROOT / entry["evidence"]).read_bytes())
        hypothesis = state["hypotheses"][KEY]
        artifact = root / hypothesis["evidence"]
        if case == "changed-bytes":
            artifact.write_bytes(artifact.read_bytes() + b"\n")
        elif case == "missing-artifact":
            artifact.unlink()
        elif case == "path-escape":
            secret = root / "outside.json"
            secret.write_text("synthetic private material")
            artifact.unlink()
            artifact.symlink_to(secret)
        elif case == "changed-decision":
            hypothesis["status"] = "rejected"
        elif case == "invalid-hash":
            hypothesis["evidence_sha256"] = "short"
        elif case == "unqueued-evidence":
            for entry in state["hypotheses"].values():
                entry.pop("evidence")
                entry.pop("evidence_sha256")
                entry["status"] = "queued"
        if baseline_only:
            path = root / "state.json"
            path.write_text(as_json(state))
            rsi.load_state(path)
            return {"checked": 0, "issues": {}, "pass_": None}
        with patch("scripts.rsi.ROOT", new=root), patch("scripts.rsi.git", side_effect=AssertionError("audit must run locally without Git")):
            return rsi.audit(state)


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
    names = load(ROOT / PROTOCOL)["suites"]["evidence-log-audit"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        count, issues = EXPECTED[name]
        expected = dict(version=1, checked=count, issues=issues, pass_=not issues)
        rows[name] = dict(expected=expected, observed=evaluate(name, args.baseline_only))
    passed = None if args.baseline_only else all(row["expected"] == row["observed"] for row in rows.values())
    print(as_json(dict(version=1, suite="evidence-log-audit", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
