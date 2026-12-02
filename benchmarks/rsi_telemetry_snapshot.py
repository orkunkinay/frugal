"""Check bounded deferred telemetry against mutable state and chronology."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "bounded-telemetry-snapshot-buffer"
PROTOCOL = "rsi/telemetry-snapshot-protocol-v1.json"
HARNESS = "benchmarks/rsi_telemetry_snapshot.py"

FIXTURES = {
    "mutated-critical": ([7, 10, 20, 35], True, 8),
    "healthy": ([7, 10, 20, 35], False, 8),
    "over-cap-healthy": ([7, 10, 20, 35, 50, 80, 100], False, 3),
    "over-cap-critical": ([7, 10, 20, 35, 50, 80, 100], True, 3),
    "zero-cap": ([7, 10, 20], False, 0),
    "at-cap": ([7, 10, 20], False, 3),
    "static-critical": ([7, 7, 7], True, 3),
    "empty": ([], False, 3),
}


def shape(values, keep, cap, candidate):
    payload = {"version": 0, "count": 0}
    eager = []
    deferred = []
    missed = []
    peak = 0

    def encode(stage, version, count):
        return as_json({"stage": stage, "version": version, "count": count})

    def emit(item):
        deferred.append(encode(*item))

    buffer = candidate(cap, emit) if candidate else None
    for stage, amount in enumerate(values):
        payload["version"] = amount
        payload["count"] = amount * 2
        eager.append(encode(stage, payload["version"], payload["count"]))
        missed.append((stage, payload))
        if buffer is not None:
            buffer.capture(stage, payload)
            peak = max(peak, len(buffer.pending))
    late = [encode(stage, state["version"], state["count"]) for stage, state in missed] if keep else []
    records = None
    if buffer is not None:
        buffer.finish(keep)
        wanted = eager if keep else eager[:max(0, len(eager) - cap)]
        records = dict(match=deferred == wanted and len(buffer.pending) == 0,
                       retained=len(deferred), peak=peak, digest=sha256(as_json(deferred).encode()).hexdigest())
    return dict(stages=len(eager), required=keep,
                late=late == eager if keep else None, result=records, limit=cap)


def isolate(candidate):
    if candidate is None:
        return None
    first, second = [], []
    a = candidate(1, first.append)
    b = candidate(2, second.append)
    state = dict(version=0, count=0)
    a.capture(0, state)
    state.update(version=1, count=7)
    b.capture(0, state)
    state.update(version=2, count=14)
    a.capture(1, state)
    state.update(version=3, count=21)
    b.capture(1, state)
    a.finish(True)
    b.finish(True)
    return [list(map(list, first)), list(map(list, second))]


def generated(trials, candidate):
    rng = Random(103233)
    matches = saved = wrong_late = 0
    for _ in range(trials):
        values = [rng.randrange(64) for _ in range(rng.randrange(21))]
        keep, cap = bool(rng.randrange(2)), rng.randrange(9)
        row = shape(values, keep, cap, candidate)
        wrong_late += row["late"] is False
        result = row["result"]
        if result:
            matches += result["match"] and result["peak"] <= cap
            saved += result["retained"] < row["stages"]
    return dict(cases=trials, matches=matches, avoided=saved, incorrect_late=wrong_late)


def measure(contract):
    try:
        from benchmarks.fixtures.telemetry_snapshot import DetailBuffer
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.telemetry_snapshot":
            raise
        DetailBuffer = None
    rows = {key: shape(*FIXTURES[key], DetailBuffer) for key in contract["expected"]}
    rows["isolation"] = isolate(DetailBuffer)
    rows["seeded"] = generated(contract["trials"], DetailBuffer)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row, old = rows[name], baseline[name]
        result = row["result"]
        if not (old["result"] is None and result["match"] and result["peak"] <= row["limit"]
                and [result["retained"], row["late"]] == expected
                and all(row[key] == old[key] for key in ("stages", "required", "late", "limit"))):
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (rows["isolation"] == contract["isolation"] and baseline["isolation"] is None
            and row["cases"] == row["matches"] == contract["trials"]
            and row["incorrect_late"] == old["incorrect_late"] >= contract["minimum_wrong_late"]
            and contract["minimum_savings"] <= row["avoided"] <= row["cases"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
