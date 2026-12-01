"""Measure a read-first SQLite duplicate-admission prototype."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import hashlib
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

PROTOCOL = "rsi/sqlite-replay-protocol-v1.json"
HARNESS = "benchmarks/rsi_sqlite_replay.py"


class MeteredGovernor(Governor):
    def __init__(self, *args, **kwargs):
        self.work = Counter(write_transactions=0, read_probes=0)
        self.counter_lock = Lock()
        super().__init__(*args, **kwargs)

    def count(self, meter):
        with self.counter_lock:
            self.work[meter] += 1

    @contextmanager
    def transaction(self):
        self.count("write_transactions")
        with super().transaction() as execute:
            yield execute


def shape(name):
    if name == "replay-heavy":
        seed = [f"ready-{index}" for index in range(9)]
        return seed, seed * 10 + [f"fresh-{index}" for index in range(10)], 110, 1
    if name == "all-fresh":
        return [], [f"fresh-{index}" for index in range(100)], 110, 1
    return [], [f"job-{index}" for index in range(24)] * 6, 8, 8


def trial(name, candidate):
    seed, keys, limit, workers = shape(name)
    config = dict(version=1, start=10, end=20, budget={"units": limit}, reserve={"units": 0},
                  burst={"units": limit}, operations={"job": {
                      "run": {"cost": {"units": 1}, "priority": "essential"},
                  }})
    with TemporaryDirectory() as directory:
        dbpath = Path(directory) / "budget.sqlite"
        governor = MeteredGovernor(dbpath, config, clock=lambda: 12)
        for key in seed:
            assert governor.admit("job", key).status == "admitted"
        governor.work.clear()
        if candidate:
            from benchmarks.fixtures.sqlite_replay_probe import admit
        else:
            def admit(meter, operation, key):
                return meter.admit(operation, key)
        start = perf_counter()
        if workers > 1:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                decisions = list(pool.map(lambda key: admit(governor, "job", key), keys))
        else:
            decisions = [admit(governor, "job", key) for key in keys]
        elapsed = (perf_counter() - start) * 1000
        counts = dict(Counter(decision.status for decision in decisions))
        admitted = [decision.receipt for decision in decisions if decision.status == "admitted"]
        with closing(sqlite3.connect(dbpath)) as db:
            ledger_rows = db.execute("SELECT COUNT(*) FROM frugal_admissions").fetchone()[0]
            total = db.execute("SELECT total FROM frugal_cycles WHERE start = 10").fetchone()[0]
        quality = dict(counts=counts, ledger_rows=ledger_rows, ledger_total=total,
                       unique_live_receipts=len(admitted) == len(set(admitted)) and None not in admitted,
                       within_ceiling=ledger_rows <= limit,
                       no_receipt_on_non_admission=all(item.receipt is None for item in decisions if item.status != "admitted"))
        return dict(quality=quality, writes=governor.work["write_transactions"], probes=governor.work["read_probes"],
                    elapsed_ms=round(elapsed, 1))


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
    names = load(ROOT / PROTOCOL)["suites"]["sqlite-replay-fast-path"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        base = trial(name, False)
        rows[name] = dict(baseline=base)
        if not args.baseline_only:
            item = rows[name]["candidate"] = trial(name, True)
            rows[name]["passed"] = (base["quality"] == item["quality"]
                                    and (2 * item["writes"] <= base["writes"] if name == "replay-heavy" else True)
                                    and (10 * (item["writes"] + item["probes"]) <= 11 * base["writes"]
                                         if name == "all-fresh" else True))
    print(as_json(dict(version=1, suite="sqlite-replay-fast-path", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passed"] for row in rows.values()))))


if __name__ == "__main__":
    main()
