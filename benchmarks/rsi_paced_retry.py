"""Verify optional pacing hints against actual local admission decisions."""

import argparse
import hashlib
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

PROTOCOL = "rsi/paced-retry-protocol-v1.json"
HARNESS = "benchmarks/rsi_paced_retry.py"
START, END = 100, 200
EXPECTED = {
    "bytes-limited": dict(first_time=150, attempts=2, status="admitted", hint=150),
    "money-limited": dict(first_time=140, attempts=2, status="admitted", hint=140),
    "cycle-end": dict(first_time=100, attempts=1, status="deferred", hint=None),
    "essential-fallback": dict(first_time=100, attempts=1, status="admitted", hint=None),
    "essential-blocked": dict(first_time=100, attempts=1, status="deferred", hint=None),
    "in-flight-limit": dict(first_time=100, attempts=1, status="deferred", hint=None),
    "frozen-ledger": dict(first_time=100, attempts=1, status="frozen", hint=None),
    "competing-work": dict(first_time=150, attempts=2, status="deferred", hint=150),
}


def configuration(name):
    rule = dict(priority="optional", cost={"bytes": 50, "money": 6})
    if name == "money-limited":
        rule["cost"] = {"bytes": 5, "money": 9}
    if name == "cycle-end":
        rule["cost"] = {"bytes": 80, "money": 6}
    if name in {"in-flight-limit", "frozen-ledger"}:
        rule.update(cost={"bytes": 5, "money": 1}, max_in_flight=1)
    actions = {"refresh": rule}
    if name in {"essential-fallback", "essential-blocked"}:
        actions["fallback"] = dict(priority="essential", cost={
            "bytes": 2 if name == "essential-fallback" else 101, "money": 1})
    operations = {"page": actions, "compete": {"render": dict(priority="essential", cost={"bytes": 10, "money": 1})}}
    return dict(version=1, start=START, end=END, budget={"bytes": 100, "money": 20},
                reserve={"bytes": 20, "money": 2}, burst={"bytes": 20, "money": 3}, operations=operations)


def flows(name):
    until = 150 if name in {"bytes-limited", "competing-work"} else 140 if name == "money-limited" else 100
    return until


def trial(name, hints):
    until = flows(name)
    with TemporaryDirectory() as directory:
        now = START
        path = Path(directory) / "local.sqlite"
        governor = Governor(path, configuration(name), clock=lambda: now)
        if name in {"in-flight-limit", "frozen-ledger"}:
            previous = governor.admit("page", "existing")
            assert previous.status == "admitted"
            if name == "frozen-ledger":
                governor.settle(previous.receipt, {"bytes": 6, "money": 1})
        attempts = 0
        early_hint = None
        while now <= until:
            if name == "competing-work" and now == until:
                assert governor.admit("compete", "other-work").status == "admitted"
            result = (governor.admit("page", "same-stable-key", retry_hint=True)
                      if hints else governor.admit("page", "same-stable-key"))
            attempts += 1
            next_try = result.retry_at if hints else None
            if attempts == 1:
                early_hint = next_try
            if result.status != "deferred" or now == until:
                break
            if next_try is not None:
                assert next_try > now
            now = min(until, next_try or now + 1)
        with sqlite3.connect(path) as db:
            total = db.execute("SELECT total FROM frugal_cycles WHERE start=100").fetchone()[0]
            count = db.execute("SELECT COUNT(*) FROM frugal_admissions").fetchone()[0]
        return dict(first_time=now, attempts=attempts, status=result.status, hint=early_hint,
                    total=total, reservations=count, action=result.action)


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
    names = load(ROOT / PROTOCOL)["suites"]["paced-retry"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        before = trial(name, False)
        rows[name] = dict(baseline=before, expected=EXPECTED[name])
        if not args.baseline_only:
            after = rows[name]["candidate"] = trial(name, True)
            rows[name]["passed"] = (all(after[key] == value for key, value in EXPECTED[name].items())
                                    and all(before[key] == after[key] for key in ("first_time", "status", "total", "reservations", "action"))
                                    and (after["attempts"] < before["attempts"] if flows(name) > START else
                                         after["attempts"] == before["attempts"]))
    print(as_json(dict(version=1, suite="paced-retry", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passed"] for row in rows.values()))))


if __name__ == "__main__":
    main()
