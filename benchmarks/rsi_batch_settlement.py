"""Compare single and grouped settlement of completed reservations."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter, perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from runtime.governor import Governor

SUITE = "batch-budget-settlement"
PROTOCOL = "rsi/batch-settlement-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_settlement.py"
ERRORS = {"conflict", "unknown", "cross-cycle", "invalid"}


class ObservedLedger(Governor):
    def __init__(self, path, config, counters, lock):
        self.counters, self.lock = counters, lock
        super().__init__(path, config, clock=lambda: config["start"])

    def count(self, name):
        with self.lock:
            self.counters[name] += 1

    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            self.count("transaction")

            def measured(statement, args=()):
                for name, start in (
                    ("budget-read", "SELECT total, external, frozen"),
                    ("budget-write", "UPDATE frugal_cycles SET total ="),
                    ("receipt-write", "UPDATE frugal_admissions SET actual ="),
                ):
                    if statement.startswith(start):
                        self.count(name)
                return execute(statement, args)

            yield measured


def units(calls, bandwidth):
    return {"calls": calls, "bytes": bandwidth}


def ledger_snapshot(path):
    with sqlite3.connect(path) as connection:
        cycles = list(connection.execute("SELECT start, total, frozen FROM frugal_cycles ORDER BY start"))
        receipts = list(connection.execute("SELECT cycle, actual FROM frugal_admissions ORDER BY cycle, key"))
    actuals = [(start, None if actual is None else json.loads(actual)) for start, actual in receipts]
    return dict(cycles=[dict(start=start, total=json.loads(total), frozen=bool(frozen))
                        for start, total, frozen in cycles],
                receipts=len(actuals), settled=sum(actual is not None for _, actual in actuals),
                actuals_sha256=hashlib.sha256(as_json(actuals).encode()).hexdigest())


def replay(name, candidate):
    operation = dict(priority="essential", cost=units(4, 9))
    if name == "release-in-flight":
        operation["max_in_flight"] = 2
    config = dict(version=1, start=100, end=200, budget=units(2000, 2000),
                  reserve=units(0, 0), burst=units(2000, 2000), operations={"job": {"run": operation}})
    count = 96 if name == "steady" else 32 if name == "parallel" else 2 if name == "release-in-flight" else 4
    with TemporaryDirectory() as directory:
        path = Path(directory) / "ledger.sqlite3"
        counters, lock = Counter(), Lock()
        worker = ObservedLedger(path, config, counters, lock)
        receipts = [worker.admit("job", f"original-{i}").receipt for i in range(count)]
        entries = [(receipt, units(1, 2)) for receipt in receipts]
        extra = {"before": None}
        if name == "duplicate":
            entries.insert(2, entries[0])
        elif name == "overshoot":
            entries[0] = (receipts[0], units(5, 1))
            entries[1] = (receipts[1], units(0, 0))
        elif name == "conflict":
            worker.settle(*entries[2])
            entries = [entries[0], (receipts[2], units(2, 2))]
        elif name == "unknown":
            entries = [entries[0], ("e" * 64, units(1, 2))]
        elif name == "cross-cycle":
            previous = receipts[0]
            worker = ObservedLedger(path, dict(config, start=200, end=300), counters, lock)
            new = worker.admit("job", "next-cycle-0").receipt
            entries = [(new, units(1, 2)), (previous, units(1, 2))]
        elif name == "release-in-flight":
            extra["before"] = worker.admit("job", "replacement").status
        start_state = ledger_snapshot(path)
        counters.clear()

        def settle(group):
            if candidate:
                worker.settle_batch(group)
            else:
                for entry in group:
                    worker.settle(*entry)

        started = perf_counter_ns()
        error = None
        try:
            if name == "invalid":
                if candidate:
                    for invalid in (
                        [], entries * 9, [entries[0], ("bad", units(1, 2))],
                        [entries[0], (receipts[1], {"calls": 0})], [object()],
                    ):
                        try:
                            settle(invalid)
                        except ValueError:
                            continue
                        raise AssertionError("accepted invalid actuals or receipts")
                error = "invalid"
            elif name == "parallel":
                groups = [[*entries[i:i + 4], entries[0]] for i in range(0, len(entries), 4)]
                with ThreadPoolExecutor(max_workers=4) as pool:
                    list(pool.map(settle, groups))
            else:
                for start in range(0, len(entries), 16):
                    settle(entries[start:start + 16])
        except ValueError:
            assert name in ERRORS
            error = name
        elapsed_us = round((perf_counter_ns() - started) / 1000)
        effort = [counters[key] for key in ("transaction", "budget-read", "budget-write", "receipt-write")]
        end_state = ledger_snapshot(path)
        if name in {"overshoot", "release-in-flight", "parallel"}:
            extra["after"] = worker.admit("job", "replacement").status
        return dict(effort=effort, before=start_state, after=end_state, error=error, extra=extra, elapsed_us=elapsed_us)


def measure(name, candidate):
    result = replay(name, candidate)
    if name == "steady":
        samples = [result["elapsed_us"], *[replay(name, candidate)["elapsed_us"] for _ in range(4)]]
        result.update(elapsed_us=median(samples), samples_us=samples)
    return result


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    rows = {name: measure(name, not args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["effort"] == contract["targets"][key]
                     and row["after"] == (baseline[key]["before"] if key in contract["atomic"] else baseline[key]["after"])
                     and all(row[field] == baseline[key][field] for field in ("before", "extra", "error"))
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
