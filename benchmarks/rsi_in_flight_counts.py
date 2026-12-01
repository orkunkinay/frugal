"""Measure in-flight query reuse through rollback, restarts and contention."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Lock
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from runtime.governor import Governor

SUITE = "batch-in-flight-counts"
PROTOCOL = "rsi/batch-in-flight-protocol-v1.json"
HARNESS = "benchmarks/rsi_in_flight_counts.py"


class Metered(Governor):
    def __init__(self, path, config, clock, counters, lock):
        self.counters, self.lock = counters, lock
        super().__init__(path, config, clock=clock)

    @contextmanager
    def transaction(self):
        with super().transaction() as execute:
            def counted(statement, values=()):
                if statement.startswith("SELECT COUNT(*) FROM frugal_admissions"):
                    with self.lock:
                        self.counters["in-flight"] += 1
                return execute(statement, values)

            yield counted


def replay(name):
    cap = 5 if name == "parallel" else 2
    options = {"main": dict(priority="optional", cost={"units": 3}, max_in_flight=cap)}
    if name == "mixed":
        options["backup"] = dict(priority="essential", cost={"units": 1}, max_in_flight=3)
    if name == "budget-skip":
        options["main"]["cost"] = {"units": 201}
        options["backup"] = dict(priority="essential", cost={"units": 1})
    operations = {"job": options, "other": {"main": dict(priority="essential", cost={"units": 1}, max_in_flight=1)}}
    config = dict(version=1, start=100, end=200, budget={"units": 200},
                  reserve={"units": 0}, burst={"units": 200}, operations=operations)
    count = 32 if name in {"parallel", "backlog"} else 1 if name == "single" else 8
    work = [("job", f"pending-{i}") for i in range(count)]
    clock = 100
    counters, lock = Counter(), Lock()
    with TemporaryDirectory() as directory:
        path = Path(directory) / "ledger.sqlite3"

        def connect():
            return Metered(path, config, lambda: clock, counters, lock)

        guard = connect()
        if name == "mixed":
            work = [item for i, work_item in enumerate(work) for item in (work_item, ("other", f"other-{i}"))]
        elif name == "duplicate":
            work[1] = work[0]
        elif name in {"restart", "refund", "expired"}:
            existing = guard.admit_batch([("job", "existing-0"), ("job", "existing-1")])
            if name == "restart":
                guard = connect()
            if name == "expired":
                clock = 200
                work[0] = ("job", "existing-0")
        elif name == "rollback":
            guard.admit("other", "existing-0")
            work.insert(1, ("job", "existing-0"))
        counters.clear()
        error = None
        decisions = []
        try:
            if name == "parallel":
                workers = [guard, connect(), connect(), connect()]

                def submit(start):
                    return workers[start // 4 % len(workers)].admit_batch(work[start:start + 4])

                with ThreadPoolExecutor(max_workers=4) as pool:
                    decisions = [row for batch in pool.map(submit, range(0, len(work), 4)) for row in batch]
            elif name == "refund":
                decisions.extend(guard.admit_batch(work[:4]))
                guard.settle_batch([(decision.receipt, {"units": 1}) for decision in existing])
                decisions.extend(guard.admit_batch(work[4:]))
            else:
                decisions = guard.admit_batch(work)
        except ValueError as problem:
            if name != "rollback":
                raise
            error = str(problem)
        queries = counters["in-flight"]
        with sqlite3.connect(path) as connection:
            total, frozen = connection.execute("SELECT total, frozen FROM frugal_cycles").fetchone()
            active = connection.execute("""SELECT operation, action, COUNT(*) FROM frugal_admissions
                WHERE actual IS NULL GROUP BY operation, action ORDER BY operation, action""").fetchall()
        outcomes = [(item.status, item.action, item.receipt is not None) for item in decisions]
        if name == "parallel":
            outcomes.sort(key=str)
        fingerprint = hashlib.sha256(as_json(outcomes).encode()).hexdigest()
        return dict(queries=queries, total=json.loads(total), frozen=bool(frozen), active=[list(row) for row in active],
                    outcomes=fingerprint, admitted=sum(item.status == "admitted" for item in decisions), error=error)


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
    rows = {name: replay(name) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["queries"] == contract["queries"][key]
                     and all(value == baseline[key][field] for field, value in row.items() if field != "queries")
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
