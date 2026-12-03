"""Compare replicated payload retention with a single local spool and durable sink cursors."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sqlite3
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "shared-drain-spool-retention"
PROTOCOL = "rsi/shared-drain-spool-protocol-v1.json"
HARNESS = "benchmarks/rsi_shared_drain_spool.py"
SINKS = ("a", "b")


class CopySpool:
    """Durably store an independent pending copy for each sink in one SQLite file."""

    def __init__(self, path, limit):
        self.db = sqlite3.connect(path)
        self.limit = limit
        self.db.executescript("""
            PRAGMA journal_mode=WAL;
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS source (singleton INTEGER PRIMARY KEY CHECK (singleton = 1), position INTEGER NOT NULL);
            INSERT OR IGNORE INTO source VALUES (1, 0);
            CREATE TABLE IF NOT EXISTS pending (
                sink TEXT NOT NULL, seq INTEGER NOT NULL, payload BLOB NOT NULL,
                PRIMARY KEY (sink, seq)
            );
        """)

    def accept(self, seq, payload):
        last = self.db.execute("SELECT position FROM source").fetchone()[0]
        if seq <= last:
            return True
        if seq != last + 1:
            raise ValueError("source sequence has a gap")
        counts = self.db.execute("SELECT COUNT(*) FROM pending GROUP BY sink").fetchall()
        if any(count >= self.limit for (count,) in counts):
            return False
        with self.db:
            self.db.executemany("INSERT INTO pending VALUES (?, ?, ?)", [(sink, seq, payload) for sink in SINKS])
            self.db.execute("UPDATE source SET position = ?", (seq,))
        return True

    def next(self, sink):
        return self.db.execute("SELECT seq, payload FROM pending WHERE sink = ? ORDER BY seq LIMIT 1", (sink,)).fetchone()

    def settle(self, sink, seq):
        with self.db:
            self.db.execute("DELETE FROM pending WHERE sink = ? AND seq = ?", (sink, seq))

    def payload_bytes(self):
        return self.db.execute("SELECT COALESCE(SUM(length(payload)), 0) FROM pending").fetchone()[0]

    def close(self):
        self.db.close()


def replay(factory, directory, times, sizes, outages, limit, input_failure=None, effect_failure=None):
    path = directory / "spool.sqlite"
    spool = factory(path, limit)
    effects = {sink: {} for sink in SINKS}
    attempts = {sink: 0 for sink in SINKS}
    transport = []
    cursor = blocked = wire = peak = retained = restarts = 0
    last = len(times)
    values = [(seq, bytes([seq % 251]) * size) for seq, size in enumerate(sizes, 1)]
    try:
        for now in range(4 * len(times) + times[-1] + max((end for _, end in outages.values()), default=0) + 3):
            if cursor < last and times[cursor] <= now:
                if spool.accept(*values[cursor]):
                    if now == input_failure:
                        spool.close()
                        spool = factory(path, limit)
                        restarts += 1
                    else:
                        cursor += 1
                else:
                    blocked += 1
            peak = max(peak, spool.payload_bytes())
            for sink in SINKS:
                left, right = outages.get(sink, (0, 0))
                if left <= now < right:
                    continue
                next_event = spool.next(sink)
                if next_event is None:
                    continue
                seq, payload = next_event
                attempts[sink] += 1
                wire += len(payload)
                digest = sha256(payload).hexdigest()
                transport.append((sink, seq, now, digest))
                effects[sink].setdefault(seq, (now, digest))
                if (sink, now) == effect_failure:
                    spool.close()
                    spool = factory(path, limit)
                    restarts += 1
                    break
                spool.settle(sink, seq)
            pending = spool.payload_bytes()
            retained = max(retained, pending)
            if cursor == last and pending == 0:
                break
    finally:
        spool.close()
    expected = {seq: sha256(payload).hexdigest() for seq, payload in values}
    complete = all({seq: digest for seq, (_, digest) in observed.items()} == expected
                   and list(observed) == list(expected) for observed in effects.values())
    complete &= all(expected.get(seq) == digest for _, seq, _, digest in transport)
    lag = {sink: max((stamp - times[seq - 1] for seq, (stamp, _) in sink_effects.items()), default=0)
           for sink, sink_effects in effects.items()}
    first_effects = sha256(as_json([list(effects[sink].items()) for sink in SINKS]).encode()).hexdigest()
    return dict(delivered={sink: len(hits) for sink, hits in effects.items()}, complete=complete, maximum_lag=lag,
                verified_effects=first_effects, verified_transport=sha256(as_json(transport).encode()).hexdigest(),
                pending=pending, attempted=attempts, wire_bytes=wire,
                source_receipts=cursor, blocked=blocked, reopened=restarts, peak_bytes=peak, retained_bytes=retained)


def run_case(factory, work):
    with TemporaryDirectory(prefix="frugal-drain-spool-") as path:
        return replay(factory, Path(path), *work)


def fixtures():
    times = list(range(12))
    sizes = [250] * len(times)
    return {
        "healthy": (times, sizes, {}, 12),
        "single-outage": (times, sizes, {"a": (1, 11)}, 12),
        "dual-outage": (times, sizes, {"a": (1, 11), "b": (1, 11)}, 12),
        "capacity": (times, sizes, {"a": (1, 11), "b": (1, 11)}, 4),
        "receipt-loss": (times, sizes, {}, 12, 2, ("a", 5)),
        "isolated-restart": (times, sizes, {"a": (1, 11)}, 12, 3, ("b", 5)),
    }


def matched(before, after):
    storage = {"peak_bytes", "retained_bytes"}
    return before["complete"] and after["complete"] and all(
        before[key] == after[key] for key in before if key not in storage
    )


def generated(count, candidate):
    rng = Random(392502)
    exact = retained_less = ties = gated = restarts = 0
    references = []
    for _ in range(count):
        items = rng.randrange(4, 24)
        times = sorted(rng.randrange(0, items + 1) for _ in range(items))
        sizes = [rng.randrange(128, 3000) for _ in times]
        outages = {}
        for sink in SINKS:
            if rng.randrange(4) != 0:
                left = rng.randrange(items)
                outages[sink] = left, left + rng.randrange(1, items)
        work = (times, sizes, outages, rng.randrange(3, items + 1),
                rng.randrange(items), (rng.choice(SINKS), rng.randrange(items)))
        before = run_case(CopySpool, work)
        references.append(before)
        gated += before["blocked"] > 0
        restarts += before["reopened"] > 0
        if candidate:
            after = run_case(candidate, work)
            exact += matched(before, after) and after["peak_bytes"] <= before["peak_bytes"]
            retained_less += after["retained_bytes"] < before["retained_bytes"]
            ties += after["retained_bytes"] == before["retained_bytes"]
    return dict(cases=count, matched=exact, retained_less=retained_less, retention_ties=ties, gated=gated, restarts=restarts,
                reference_digest=sha256(as_json(references).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.shared_drain_spool import SharedSpool
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.shared_drain_spool":
            raise
        SharedSpool = None
    rows = {name: dict(control=run_case(CopySpool, work),
                       candidate=run_case(SharedSpool, work) if SharedSpool else None)
            for name, work in fixtures().items()}
    rows["seeded"] = generated(contract["trials"], SharedSpool)
    return rows


def compare(rows, baseline, contract):
    if not all(rows[name]["control"] == baseline[name]["control"] and baseline[name]["candidate"] is None
               and matched(rows[name]["control"], rows[name]["candidate"])
               for name in contract["named"]):
        return False
    seed, old = rows["seeded"], baseline["seeded"]
    return (
        rows["single-outage"]["control"]["retained_bytes"] == rows["single-outage"]["candidate"]["retained_bytes"]
        and rows["dual-outage"]["control"]["retained_bytes"] == 2 * rows["dual-outage"]["candidate"]["retained_bytes"]
        and rows["capacity"]["candidate"]["blocked"] > 0
        and rows["receipt-loss"]["candidate"]["reopened"] == 2
        and rows["receipt-loss"]["candidate"]["attempted"]["a"] > rows["receipt-loss"]["candidate"]["delivered"]["a"]
        and seed["cases"] == seed["matched"] == seed["retained_less"] + seed["retention_ties"] == contract["trials"]
        and all(seed[key] == old[key] for key in ("reference_digest", "gated", "restarts"))
        and seed["retained_less"] >= contract["minimum_reductions"]
        and seed["retention_ties"] >= contract["minimum_ties"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
