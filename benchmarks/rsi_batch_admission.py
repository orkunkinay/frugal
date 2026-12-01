"""Compare ordered single and grouped admissions using an isolated shared ledger."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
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

SUITE = "batched-admissions"
PROTOCOL = "rsi/batch-admission-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_admission.py"


class Metered(Governor):
    def __init__(self, path, config, clock):
        self.writes = 0
        self.lock = Lock()
        super().__init__(path, config, clock=clock)

    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            with self.lock:
                self.writes += 1
            yield execute


def fixture(name):
    def units(calls, data):
        return {"calls": calls, "bytes": data}

    limits = units(60, 140) if name == "parallel" else units(1000, 1000)
    policy = dict(version=1, start=100, end=200, budget=limits, burst=limits, reserve=units(0, 0),
                  operations={"work": {"serve": dict(priority="optional", cost=units(3, 7))},
                              "other": {"read": dict(priority="essential", cost=units(1, 1))}})
    if name == "paced-fallback":
        policy["burst"] = units(6, 12)
        policy["operations"]["work"]["reuse"] = dict(priority="optional", cost=units(1, 2))
    if name == "in-flight":
        policy["operations"]["work"]["serve"]["max_in_flight"] = 2
        policy["operations"]["work"]["reuse"] = dict(priority="optional", cost=units(1, 2))
    length = 96 if name == "steady" else 64 if name == "parallel" else 6
    items = [("work", f"w{i}") for i in range(length)]
    if name == "duplicates":
        items[3] = items[0]
    if name == "conflict":
        items.append(("other", "seed"))
    if name == "outside-cycle":
        items[0] = ("work", "seed")
    return policy, items


def snapshot(path):
    with sqlite3.connect(path) as connection:
        totals, = connection.execute("SELECT total FROM frugal_cycles").fetchone()
        count, = connection.execute("SELECT COUNT(*) FROM frugal_admissions").fetchone()
    return dict(units=json.loads(totals), reservations=count)


def replay(name, use_batch):
    policy, items = fixture(name)
    clock = 100
    with TemporaryDirectory() as directory:
        path = Path(directory) / "ledger.sqlite3"
        guard = Metered(path, policy, lambda: clock)
        if name in {"conflict", "outside-cycle"}:
            guard.admit("work", "seed")
        if name == "outside-cycle":
            clock = 200
        before = guard.writes
        error = False
        results = []

        def reserve(group):
            if use_batch:
                return guard.admit_batch(group, retry_hint=True)
            return [guard.admit(*item, retry_hint=True) for item in group]

        started = perf_counter_ns()
        try:
            if name == "invalid-batches":
                if use_batch:
                    for invalid in ([], [("work", "x")] * 33, [("work", "x"), ("work", "")]):
                        try:
                            reserve(invalid)
                        except ValueError:
                            continue
                        raise RuntimeError("invalid batch reached the ledger")
                error = use_batch
            elif name == "parallel":
                with ThreadPoolExecutor(max_workers=4) as pool:
                    results = [item for group in pool.map(reserve, [items[i:i + 8] for i in range(0, len(items), 8)])
                               for item in group]
            else:
                results = [item for i in range(0, len(items), 16) for item in reserve(items[i:i + 16])]
        except ValueError:
            error = True
        elapsed_us = round((perf_counter_ns() - started) / 1000)
        writes = guard.writes - before
        ledger = snapshot(path)
        if name == "restart":
            reopened = Governor(path, policy, clock=lambda: clock)
            reopened.settle(results[0].receipt, {"calls": 0, "bytes": 0})
            ledger["after_settling"] = snapshot(path)
            ledger["after_restart"] = reopened.admit(*items[0]).status
        outcomes = None
        if name != "parallel":
            outcomes = [list((item.status, item.action, item.retry_at, item.receipt is not None)) for item in results]
        return dict(ledger=ledger, error=error, counts=dict(Counter(item.status for item in results)),
                    outcomes=outcomes, writes=writes, elapsed_us=elapsed_us)


def run(name, use_batch):
    result = replay(name, use_batch)
    if name == "steady":
        samples = [result["elapsed_us"], *[replay(name, use_batch)["elapsed_us"] for _ in range(4)]]
        result["elapsed_us"] = median(samples)
        result["samples_us"] = samples
    return result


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
    rows = {name: run(name, not args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["writes"] == contract["writes"][key]
                     and row["ledger"] == contract["ledgers"].get(key, baseline[key]["ledger"])
                     and row["error"] is (baseline[key]["error"] or key == "invalid-batches")
                     and all(row[field] == baseline[key][field] for field in ("outcomes", "counts"))
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
