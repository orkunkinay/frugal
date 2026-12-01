"""Compare version-keyed in-flight reuse through a local SQLite read boundary."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Lock
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load

PROTOCOL = "rsi/concurrent-cache-protocol-v1.json"
HARNESS = "benchmarks/rsi_concurrent.py"
CAPACITY = 8
VOLLEY = 8


class Boundary:
    def __init__(self, database, cache):
        self.database = database
        self.cache = cache
        self.counts = Counter()
        self.count_lock = Lock()
        with closing(sqlite3.connect(database)) as db, db:
            db.executescript("""
                CREATE TABLE grants (actor TEXT, owner TEXT, PRIMARY KEY (actor, owner));
                CREATE TABLE revisions (owner TEXT, item INT, revision INT, value TEXT,
                                        PRIMARY KEY (owner, item, revision));
                INSERT INTO grants VALUES ('alice', 'a'), ('bob', 'b');
            """)
            db.executemany("INSERT INTO revisions VALUES (?, ?, ?, ?)",
                           [(tenant, item, 1, f"{tenant}:{item}:1") for tenant in "ab" for item in range(8)])

    def update(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("INSERT INTO revisions VALUES ('a', 0, 2, 'a:0:2')")

    def revoke(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.execute("DELETE FROM grants WHERE actor = 'alice' AND owner = 'a'")

    def count(self, meter):
        with self.count_lock:
            self.counts[meter] += 1

    def read(self, actor, owner, item, *, barrier=None, entered=None, release=None, fail=False):
        self.count("scope_queries")
        with closing(sqlite3.connect(self.database)) as db:
            snapshot = db.execute("""
                SELECT r.revision FROM grants g JOIN revisions r ON g.owner = r.owner
                WHERE g.actor = ? AND g.owner = ? AND r.item = ?
                ORDER BY r.revision DESC LIMIT 1
            """, (actor, owner, item)).fetchone()
        if snapshot is None:
            return "denied"
        key = owner, item, snapshot[0]
        if barrier:
            barrier.wait(timeout=5)

        def fetch():
            self.count("source_reads")
            if entered:
                entered.set()
            if release and not release.wait(5):
                raise TimeoutError("controlled origin remained blocked")
            if fail:
                raise OSError("fixture read failure")
            with closing(sqlite3.connect(self.database)) as db:
                return db.execute("SELECT value FROM revisions WHERE owner=? AND item=? AND revision=?",
                                  key).fetchone()[0]

        try:
            return self.cache.get(key, fetch) if self.cache is not None else fetch()
        except OSError:
            return "read-failed"


def replay(name, candidate):
    if candidate:
        from benchmarks.fixtures.concurrent_revision import ConcurrentRevisionCache
        cache = ConcurrentRevisionCache(CAPACITY)
    else:
        cache = None
    with TemporaryDirectory() as directory:
        route = Boundary(Path(directory) / "local.sqlite", cache)
        with ThreadPoolExecutor(max_workers=VOLLEY + 1) as workers:
            def volley(items):
                barrier = Barrier(len(items))
                pending = [workers.submit(route.read, *item, barrier=barrier) for item in items]
                return [job.result(timeout=6) for job in pending]

            repeated = [("alice", "a", 0)] * VOLLEY
            if name == "warm":
                output = volley(repeated) + volley(repeated)
            elif name == "cold":
                output = volley([("alice", "a", item) for item in range(VOLLEY)])
                output += volley([("bob", "b", item) for item in range(VOLLEY)])
            elif name == "update-during-read":
                entered, release = Event(), Event()
                old = workers.submit(route.read, *repeated[0], entered=entered, release=release)
                try:
                    if not entered.wait(5):
                        raise TimeoutError("old lookup never reached the origin")
                    route.update()
                    output = volley(repeated)
                finally:
                    release.set()
                output = [old.result(timeout=6)] + output + [route.read(*repeated[0])]
            elif name == "tenant-and-revoke":
                output = volley([("alice", "a", 0), ("bob", "b", 0)] * 4)
                output.append(route.read("bob", "a", 0))
                route.revoke()
                output.extend([route.read("alice", "a", 0), route.read("bob", "b", 0)])
            else:
                output = [route.read(*repeated[0], fail=True)] + volley(repeated)

    expected = {"warm": ["a:0:1"] * 16,
                "cold": [f"{tenant}:{item}:1" for tenant in "ab" for item in range(8)],
                "update-during-read": ["a:0:1"] + ["a:0:2"] * 9,
                "tenant-and-revoke": ["a:0:1", "b:0:1"] * 4 + ["denied", "denied", "b:0:1"],
                "failed-read": ["read-failed"] + ["a:0:1"] * 8}
    return dict(output=output, correct=output == expected[name], **route.counts,
                peak_entries=cache.peak_entries if candidate else 0,
                peak_inflight=cache.peak_inflight if candidate else 0)


def passes(name, direct, candidate):
    return (direct["correct"] and candidate["correct"] and direct["output"] == candidate["output"]
            and direct["scope_queries"] == candidate["scope_queries"]
            and candidate["peak_entries"] <= CAPACITY and candidate["peak_inflight"] <= CAPACITY
            and candidate["source_reads"] <= direct["source_reads"]
            and (name not in {"warm", "update-during-read"} or candidate["source_reads"] < direct["source_reads"]))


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
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(pinned)
    names = load(ROOT / PROTOCOL)["suites"]["concurrent-revision"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        before = perf_counter()
        row = dict(direct=replay(name, False), direct_ms=round((perf_counter() - before) * 1000, 2))
        if not args.baseline_only:
            after = perf_counter()
            row["candidate"] = replay(name, True)
            row["candidate_ms"] = round((perf_counter() - after) * 1000, 2)
            row["passes"] = passes(name, row["direct"], row["candidate"])
        rows[name] = row
    print(as_json(dict(version=1, suite="concurrent-revision", protocol_anchor=anchor,
                       protocol_digest=digest.hexdigest(), candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))))


if __name__ == "__main__":
    main()
