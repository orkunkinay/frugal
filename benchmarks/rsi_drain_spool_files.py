"""Measure SQLite database and WAL lengths in the matched drain relay replay."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sqlite3
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.shared_drain_spool import SharedSpool
from benchmarks.frozen_checked import run
from benchmarks.rsi_shared_drain_spool import CopySpool, matched, run_case
from engine.data import as_json

SUITE = "drain-spool-file-footprint"
PROTOCOL = "rsi/drain-spool-files-protocol-v1.json"
HARNESS = "benchmarks/rsi_drain_spool_files.py"
INPUTS = ("benchmarks/fixtures/shared_drain_spool.py", "benchmarks/rsi_shared_drain_spool.py")
ONE_SINK = {"a": (1, 19)}
BOTH_SINKS = dict(ONE_SINK, b=(1, 19))


def traces():
    def work(size, outages, *, capacity=24, fail=False):
        return (list(range(24)), [size] * 24, outages, capacity, 3 if fail else None, ("a", 12) if fail else None)

    return {
        "small-healthy": (work(80, {}), 1000),
        "small-dual": (work(80, BOTH_SINKS), 1000),
        "one-sink": (work(250, ONE_SINK), 1000),
        "dual-default": (work(16000, BOTH_SINKS), 1000),
        "dual-frequent": (work(16000, BOTH_SINKS), 8),
        "dual-append": (work(16000, BOTH_SINKS), 0),
        "capacity-receipt-loss": (work(2048, ONE_SINK, capacity=6, fail=True), 8),
    }


def same_semantics(left, right):
    return matched(left, right) and left["source_receipts"] == right["source_receipts"] > 0


def sample(work, checkpoints, observer):
    control, shared = run_case(CopySpool, work), run_case(SharedSpool, work)
    reference = dict(quality=same_semantics(control, shared), count=control["source_receipts"],
                     blocked=control["blocked"], reopened=control["reopened"], wire=control["wire_bytes"],
                     retained=[control["retained_bytes"], shared["retained_bytes"]],
                     trace=control["verified_transport"])
    if observer is None:
        return dict(profile=reference, files=None, verified=None)
    left, left_files = observer(CopySpool, run_case, work, checkpoints)
    right, right_files = observer(SharedSpool, run_case, work, checkpoints)
    return dict(profile=reference, files=[left_files, right_files], verified=left == control and right == shared)


def generated(count, observer):
    rng = Random(838204)
    rows = []
    aligned = lower = higher = tied = extra = after_close_ties = 0
    for _ in range(count):
        length = rng.randrange(6, 20)
        stamps = sorted(rng.randrange(length) for _ in range(length))
        sizes = [rng.choice([80, 250, 768, 2048, 16000]) for _ in stamps]
        outages = {key: (rng.randrange(1, 5), rng.randrange(6, length + 2)) for key in ("a", "b")
                   if rng.randrange(3)}
        work = (stamps, sizes, outages, rng.randrange(4, length + 1), rng.randrange(length))
        row = sample(work, rng.choice((0, 8, 1000)), observer)
        rows.append(row["profile"])
        if observer is not None:
            aligned += row["verified"] and row["profile"]["quality"]
            left, right = row["files"]
            lower += left["combined_peak"] > right["combined_peak"]
            higher += left["combined_peak"] < right["combined_peak"]
            tied += left["combined_peak"] == right["combined_peak"]
            extra += len(set(row["profile"]["retained"])) == 1 and left["combined_peak"] != right["combined_peak"]
            after_close_ties += left["database_after_close"] == right["database_after_close"]
    return dict(cases=count, aligned=aligned, decreases=lower, increases=higher, ties=tied,
                logical_tie_only=extra, post_close_ties=after_close_ties,
                reference_digest=sha256(as_json(rows).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.drain_spool_files import observe_files
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.drain_spool_files":
            raise
        observe_files = None
    rows = {name: sample(*work, observe_files) for name, work in traces().items()}
    rows["seeded"] = generated(contract["trials"], observe_files)
    return rows


def file_shapes(rows, contract):
    for name in contract["named"]:
        row = rows[name]
        left, right = row["files"]
        for file in (left, right):
            if not (file["page_bytes"] == 4096 and file["samples"] > 0
                    and file["combined_peak"] >= max(file["database_after_close"], file["wal_peak"]) > 0
                    and file["database_after_close"] % file["page_bytes"] == 0
                    and file["wal_peak"] >= 32
                    and (file["wal_peak"] - 32) % (file["page_bytes"] + 24) == 0):
                return False
        if left["checkpoint_pages"] != right["checkpoint_pages"] or left["samples"] != right["samples"]:
            return False
    return True


def compare(rows, baseline, contract):
    if not all(rows[name]["verified"] and rows[name]["profile"]["quality"] and baseline[name]["files"] is None
               and rows[name]["profile"] == baseline[name]["profile"] for name in contract["named"]):
        return False
    small = rows["small-dual"]
    single = rows["one-sink"]
    default = rows["dual-default"]["files"]
    frequent = rows["dual-frequent"]["files"]
    seed, old = rows["seeded"], baseline["seeded"]
    return (
        file_shapes(rows, contract) and small["profile"]["retained"][0] > small["profile"]["retained"][1]
        and small["files"][0]["database_after_close"] == small["files"][1]["database_after_close"]
        and single["profile"]["retained"][0] == single["profile"]["retained"][1]
        and single["files"][0]["combined_peak"] > single["files"][1]["combined_peak"]
        and frequent[0]["combined_peak"] < default[1]["combined_peak"]
        and rows["dual-default"]["profile"] == rows["dual-frequent"]["profile"] == rows["dual-append"]["profile"]
        and rows["capacity-receipt-loss"]["profile"]["blocked"] > 0
        and rows["capacity-receipt-loss"]["profile"]["reopened"] == 2
        and seed["cases"] == seed["aligned"] == seed["decreases"] + seed["increases"] + seed["ties"] == contract["trials"]
        and seed["reference_digest"] == old["reference_digest"]
        and seed["decreases"] >= contract["minimum_decreases"]
        and seed["logical_tie_only"] >= contract["minimum_logical_ties"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
