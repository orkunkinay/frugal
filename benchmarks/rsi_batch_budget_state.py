"""Count budget-row queries inside grouped runtime admissions."""

import argparse
from collections import Counter
from contextlib import closing, contextmanager
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from runtime.governor import Governor

SUITE = "batch-budget-state"
PROTOCOL = "rsi/batch-budget-state-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_budget_state.py"


class Metered(Governor):
    def __init__(self, path, config, clock):
        self.work = Counter(reads=0, writes=0)
        super().__init__(path, config, clock=clock)

    @contextmanager
    def transaction(self):
        with super().transaction() as base:
            def execute(statement, params=()):
                if statement.startswith("SELECT total, external"):
                    self.work["reads"] += 1
                if statement.startswith("UPDATE frugal_cycles SET total = ?"):
                    self.work["writes"] += 1
                return base(statement, params)

            yield execute


def sample(name):
    limits = {"a": 100, "b": 120}
    config = dict(version=1, start=100, end=200, budget=limits, reserve={"a": 0, "b": 0},
                  burst=dict(limits), operations={
                      "work": {"fresh": dict(priority="optional", cost={"a": 2, "b": 3})},
                      "other": {"tiny": dict(priority="essential", cost={"a": 1, "b": 1})}})
    count = 32 if name == "steady" else 1 if name == "single" else 6
    items = [("work", f"job-{number}") for number in range(count)]
    if name == "duplicates-only":
        items = [("work", "seed")] * count
    if name == "conflicting-key":
        items[-1] = ("other", "seed")
    if name == "deferred-only":
        config["burst"] = {"a": 0, "b": 0}
    if name == "external-and-fallback":
        config["burst"] = {"a": 10, "b": 12}
        config["operations"]["work"]["fresh"]["max_in_flight"] = 2
        config["operations"]["work"]["cheap"] = dict(priority="optional", cost={"a": 1, "b": 2})
    clock = iter([100, 100, 200, 200, 200, 200]) if name == "rollover" else None
    return config, items, lambda: next(clock) if clock is not None else 200 if name == "outside-cycle" else 100


def evaluate(name):
    config, items, clock = sample(name)
    with TemporaryDirectory() as directory:
        path = Path(directory) / "fixture.sqlite"
        gate = Metered(path, config, clock)
        if name in {"duplicates-only", "conflicting-key", "already-frozen"}:
            gate.admit("work", "seed")
        if name == "already-frozen":
            gate.update_external({"a": 100, "b": 120})
        if name == "external-and-fallback":
            gate.update_external({"a": 3, "b": 2})
        gate.work = Counter(reads=0, writes=0)
        error = False
        try:
            result = [gate.admit(*items[0], retry_hint=True)] if name == "single" else gate.admit_batch(
                items, retry_hint=True)
        except ValueError:
            error, result = True, []
        effort = dict(gate.work)
        with closing(sqlite3.connect(path)) as ledger:
            total, external, frozen = ledger.execute("SELECT total, external, frozen FROM frugal_cycles").fetchone()
            entries = [list(row) for row in ledger.execute(
                "SELECT operation, action, reserved FROM frugal_admissions ORDER BY key")]
        data = dict(total=json.loads(total), external=json.loads(external), frozen=bool(frozen),
                    entries=entries, error=error, outcomes=[
                        [item.status, item.action, item.retry_at, item.receipt is not None] for item in result])
        if name == "external-and-fallback":
            receipt = next(item.receipt for item in result if item.receipt)
            gate.settle(receipt, {"a": 0, "b": 0})
            with closing(sqlite3.connect(path)) as ledger:
                data["settled"] = json.loads(ledger.execute("SELECT total FROM frugal_cycles").fetchone()[0])
    return dict(effort=effort, quality=hashlib.sha256(as_json(data).encode()).hexdigest(),
                admitted=sum(item.status == "admitted" for item in result), error=error)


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
    rows = {name: evaluate(name) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all([row["effort"]["reads"], row["effort"]["writes"]] == contract["effort"][name]
                     and all(row[field] == baseline[name][field] for field in ("quality", "admitted", "error"))
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
