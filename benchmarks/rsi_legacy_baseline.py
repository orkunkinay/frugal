"""Test whether historical checkout baseline copies can change recorded verdicts."""

import argparse
from copy import deepcopy
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts.rsi import verdict

PROTOCOL = "rsi/legacy-baseline-protocol-v1.json"
HARNESS = "benchmarks/rsi_legacy_baseline.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def evaluate(name):
    state = load(ROOT / "rsi/state.json")
    if name == "forecast-rejected":
        entry = state["hypotheses"]["responsive-forecast"]
        report = load(ROOT / entry["evidence"])
        return "accepted" if verdict(state, report, entry) else "rejected"
    focused = name.startswith("focused")
    suite = "diff-scan" if focused else "context"
    entry = state["hypotheses"]["focus-scan" if focused else "context-handoff"]
    report = load(ROOT / entry["evidence"])
    path = ROOT / f"rsi/evidence/{suite}-baseline.json"
    altered = deepcopy(load(path))
    case = "js-monorepo" if focused else "node"
    field = "baseline_findings" if focused else "full_findings"
    altered["rows"][case][field] += 1
    if name.endswith("tampered"):
        report["rows"][case][field] = altered["rows"][case][field]
    try:
        with patch("scripts.rsi.load", side_effect=lambda requested: altered if Path(requested) == path else load(requested)):
            return "accepted" if verdict(state, report, entry) else "rejected"
    except (ValueError, KeyError, subprocess.SubprocessError):
        return "invalid"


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
    names = load(ROOT / PROTOCOL)["suites"]["legacy-baseline"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        expected = ("rejected" if name == "forecast-rejected" else
                    "invalid" if name.endswith("tampered") else "accepted")
        rows[name] = dict(expected=expected, observed=evaluate(name))
    passed = None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values())
    print(as_json(dict(version=1, suite="legacy-baseline", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
