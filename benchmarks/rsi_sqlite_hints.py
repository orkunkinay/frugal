"""Evaluate whether local SQLite replay hints avoid needless database probes."""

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

from benchmarks.rsi_sqlite_replay import MeteredGovernor, trial
from engine.data import as_json, load

PROTOCOL = "rsi/sqlite-hints-protocol-v1.json"
HARNESS = "benchmarks/rsi_sqlite_hints.py"
WORKLOADS = {"replay-heavy", "all-fresh", "contended-cap"}
EXPECTED = {"restart": "duplicate", "stale-hint": "admitted", "wrong-operation": "invalid"}


def replay(name, optimized):
    if optimized:
        from benchmarks.fixtures.sqlite_replay_hints import ReplayHints
        prototype = ReplayHints(32)
    if name in WORKLOADS:
        if optimized:
            with patch("benchmarks.fixtures.sqlite_replay_probe.admit", new=prototype.admit):
                result = trial(name, True)
            result["peak_hints"] = prototype.peak
            return result
        result = trial(name, False)
        result["peak_hints"] = 0
        return result
    rule = {"run": {"priority": "essential", "cost": {"units": 1}}}
    config = dict(version=1, start=10, end=20, budget={"units": 10}, reserve={"units": 0},
                  burst={"units": 10}, operations={"job": rule, "other": rule})
    with TemporaryDirectory() as directory:
        db = Path(directory) / "local.sqlite"
        def open_ledger():
            return MeteredGovernor(db, config, clock=lambda: 12)
        governor = open_ledger()
        if optimized:
            assert prototype.admit(governor, "job", "key").status == "admitted"
            if name == "restart":
                prototype = ReplayHints(32)
        else:
            assert governor.admit("job", "key").status == "admitted"
        if name == "stale-hint":
            db.unlink()
        governor = open_ledger()
        governor.work.clear()
        op = "other" if name == "wrong-operation" else "job"
        try:
            decision = prototype.admit(governor, op, "key") if optimized else governor.admit(op, "key")
            status = decision.status
            assert (decision.receipt is not None) == (status == "admitted")
        except ValueError:
            status = "invalid"
        return dict(status=status, writes=governor.work["write_transactions"], probes=governor.work["read_probes"],
                    peak_hints=prototype.peak if optimized else 0)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS, "benchmarks/rsi_sqlite_replay.py"):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        if path in (PROTOCOL, HARNESS):
            digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["bounded-sqlite-hints"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        baseline = replay(name, False)
        row = rows[name] = dict(baseline=baseline)
        if name in EXPECTED:
            assert baseline["status"] == EXPECTED[name]
        if args.baseline_only:
            continue
        observed = row["candidate"] = replay(name, True)
        passed = observed["peak_hints"] <= 32
        if name in WORKLOADS:
            passed &= observed["quality"] == baseline["quality"]
        else:
            passed &= observed["status"] == EXPECTED[name]
        if name == "replay-heavy":
            passed &= 2 * observed["writes"] <= baseline["writes"] and observed["probes"] > 0
        elif name == "all-fresh":
            passed &= observed["writes"] == baseline["writes"] and observed["probes"] == 0
        elif name == "stale-hint":
            passed &= observed["writes"] == observed["probes"] == 1
        elif name == "restart":
            passed &= observed["writes"] == 1 and observed["probes"] == 0
        elif name == "wrong-operation":
            passed &= observed["writes"] == 0 and observed["probes"] == 1
        row["passed"] = passed
    print(as_json(dict(version=1, suite="bounded-sqlite-hints", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passed"] for row in rows.values()))))


if __name__ == "__main__":
    main()
