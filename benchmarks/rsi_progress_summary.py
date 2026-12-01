"""Measure the compact local handoff for a large improvement history."""

import argparse
from collections import Counter
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts import rsi

PROTOCOL = "rsi/progress-summary-protocol-v1.json"
HARNESS = "benchmarks/rsi_progress_summary.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def fixture(name, history):
    if name == "historical":
        return json.loads(git("show", f"{history}:rsi/state.json"))
    entries = {
        "empty": {},
        "queued-only": {"first": {"status": "queued", "experiment_elapsed_ms": 5000}},
        "partial-time": {"first": {"status": "accepted", "experiment_elapsed_ms": "12.75"},
                         "second": {"status": "rejected"},
                         "third": {"status": "inconclusive", "experiment_elapsed_ms": "0.25"}},
        "measured-zero": {"first": {"status": "accepted", "experiment_elapsed_ms": "0"}},
    }[name]
    return {"version": 1, "hypotheses": entries}


def expected(state):
    counts = Counter(item["status"] for item in state["hypotheses"].values())
    eligible = sum(counts.values()) - counts["queued"]
    timings = [Decimal(entry["experiment_elapsed_ms"]) for entry in state["hypotheses"].values()
               if entry["status"] != "queued" and entry.get("experiment_elapsed_ms") is not None]
    return dict(version=1, counts={key: counts[key] for key in ("accepted", "rejected", "inconclusive", "queued")},
                recorded_elapsed_ms=sum(timings) if timings else None,
                recorded_runs=len(timings), missing_elapsed=eligible - len(timings))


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
    protocol = load(ROOT / PROTOCOL)
    names = protocol["suites"]["progress-summary"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        state = fixture(name, protocol["history"])
        row = rows[name] = dict(expected=expected(state), state_bytes=len(as_json(state).encode()))
        if not args.baseline_only:
            row["observed"] = rsi.summary(state)
            row["summary_bytes"] = len(as_json(row["observed"]).encode())
    passed = None if args.baseline_only else (all(row["observed"] == row["expected"] for row in rows.values())
                                              and rows["historical"]["summary_bytes"] * 10 <= rows["historical"]["state_bytes"])
    print(as_json(dict(version=1, suite="progress-summary", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
