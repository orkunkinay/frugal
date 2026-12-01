"""Verify a recovery audit against historical outcomes and edited evidence."""

import argparse
from copy import deepcopy
import hashlib
import json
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

PROTOCOL = "rsi/deep-audit-protocol-v1.json"
HARNESS = "benchmarks/rsi_deep_audit.py"
FOCUS = "focus-scan"
REJECTED = "responsive-forecast"
EDITED = {"changed-digest", "changed-metric", "unknown-suite"}


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def timed(state, verify=False):
    started = perf_counter()
    with patch("scripts.rsi.subprocess.check_output", wraps=subprocess.check_output) as subprocesses:
        result = rsi.audit(state, verify=True) if verify else rsi.audit(state)
    return dict(result=result, git_calls=subprocesses.call_count, elapsed_ms=round((perf_counter() - started) * 1000, 1))


def evaluate(name, frozen, baseline_only):
    state = deepcopy(frozen)
    if name == "full-log":
        quick = timed(state)
        return dict(quick=quick, verification=None if baseline_only else timed(state, verify=True))
    key = REJECTED if name == "historical-rejection" else FOCUS
    entry = state["hypotheses"][key]
    state["hypotheses"] = {key: entry}
    report = load(ROOT / entry["evidence"])
    if name == "changed-digest":
        report["protocol_digest"] = "0" * 64
    if name == "changed-metric":
        report["rows"]["js-monorepo"]["candidate"]["reads"] = 181
    if name == "unknown-suite":
        report["suite"] = entry["suite"] = "unknown"
    if name == "historical-rejection":
        return dict(quick=timed(state), verification=None if baseline_only else timed(state, verify=True))
    with TemporaryDirectory() as directory:
        path = Path(directory) / "report.json"
        if name != "missing-artifact":
            data = (as_json(report) + "\n").encode()
            path.write_bytes(data)
            entry["evidence_sha256"] = hashlib.sha256(data).hexdigest()
        with patch("scripts.rsi.report_path", return_value=path):
            return dict(quick=timed(state), verification=None if baseline_only else timed(state, verify=True))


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
    contract = load(ROOT / PROTOCOL)
    state = json.loads(git("show", f"{contract['history']}:rsi/state.json"))
    names = contract["suites"]["deep-log-audit"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name, state, args.baseline_only) for name in names}
    passed = None
    if not args.baseline_only:
        before = load(ROOT / "rsi/evidence/deep-log-audit-baseline.json")["rows"]
        passed = all(row["quick"]["result"] == before[name]["quick"]["result"] and row["quick"]["git_calls"] == 0
                     and row["verification"]["result"]["checked"] == row["quick"]["result"]["checked"]
                     and (row["verification"]["result"]["issues"] == {FOCUS: "frozen-check-failed"}
                          if name in EDITED else row["verification"]["result"] == row["quick"]["result"])
                     for name, row in rows.items())
        passed = passed and rows["full-log"]["verification"]["git_calls"] > 0
    print(as_json(dict(version=1, suite="deep-log-audit", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
