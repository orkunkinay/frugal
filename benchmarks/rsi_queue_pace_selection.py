"""Select a pull cadence across matched traffic and restart scenarios."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "constrained-queue-pace-selection"
PROTOCOL = "rsi/queue-pace-selection-protocol-v1.json"
HARNESS = "benchmarks/rsi_queue_pace_selection.py"
INPUTS = ("benchmarks/fixtures/empty_queue_pacing.py",)
BASELINE = (("fixed", 1), ("fixed", 5), ("backoff", 5))


def replay_seconds(trace, cadence):
    mode, maximum = cadence
    arrivals, capacity, horizon, outage, _, _ = trace
    due, interval = 0, 1
    remaining = list(enumerate(arrivals))
    received, waits = [], []
    empty = 0
    for second in range(horizon + maximum * len(arrivals) + maximum + 1):
        if second >= horizon and not remaining:
            break
        if outage and outage[0] <= second < outage[1]:
            continue
        if outage and second == outage[1]:
            due, interval = second, 1
        if second != due:
            continue
        batch = [(key, stamp) for key, stamp in remaining[:capacity] if stamp <= second]
        del remaining[:len(batch)]
        received.extend(key for key, _ in batch)
        waits.extend(second - stamp for _, stamp in batch)
        empty += not batch
        if mode == "backoff":
            interval = 1 if batch else min(maximum, 2 * interval)
        else:
            interval = maximum
        due = second + interval
    waits.sort()
    p95 = waits[(95 * len(waits) + 99) // 100 - 1] if waits else 0
    return dict(empty_reads=empty, p95_wait=p95, maximum_wait=max(waits, default=0),
                committed=len(received), complete=received == list(range(len(arrivals))))


def best(traces, choices):
    possible = []
    tail_rejected = 0
    for cadence in choices:
        outcomes = [replay_seconds(trace, cadence) for trace in traces]
        if all(row["complete"] and row["p95_wait"] <= trace[4] for trace, row in zip(traces, outcomes)):
            if any(row["maximum_wait"] > trace[5] for trace, row in zip(traces, outcomes)):
                tail_rejected += 1
            else:
                total = sum(row["empty_reads"] for row in outcomes)
                worst = max(row["maximum_wait"] for row in outcomes)
                possible.append(((total, worst, cadence), outcomes))
    if not possible:
        return dict(selected=None, outcomes=[], empty_reads=None), tail_rejected
    (total, _, cadence), outcomes = min(possible)
    return dict(selected=list(cadence), outcomes=outcomes, empty_reads=total), tail_rejected


def fixtures():
    burst = [2] * 22 + [51] * 30
    isolated = [[offset, 30 + offset, 60 + offset, 90 + offset] for offset in range(1, 5)]
    return {
        "idle": [([], 4, 100, None, 1, 1)],
        "wide-isolated": [(stamps, 4, 100, None, 7, 10) for stamps in isolated],
        "tight-burst": [(burst, 5, 100, None, 8, 9), (isolated[0], 4, 100, None, 2, 4)],
        "hard-tail": [(list(range(90)) + [101], 4, 121, None, 0, 1)],
        "outage-impossible": [([5, 6, 7], 3, 25, (4, 14), 6, 6)],
        "restart-burst": [(list(range(14)) + [25] * 22, 5, 34, (20, 30), 10, 11),
                          (burst, 5, 100, None, 9, 10)],
        "phase-variation": [(stamps, 4, 100, None, 2, 3) for stamps in isolated],
    }


def trial(traces, choices, candidate):
    reference, tail_rejected = best(traces, choices)
    baseline, _ = best(traces, BASELINE)
    result = candidate(traces, choices) if candidate else None
    return dict(reference=reference, baseline=baseline, candidate=result, tail_rejected=tail_rejected)


def generated(count, choices, candidate):
    rng = Random(938016)
    matched = fewer = recovered = unreachable = hard_tail = 0
    references = []
    for _ in range(count):
        traces = []
        for _ in range(rng.randrange(2, 5)):
            span = rng.randrange(20, 120)
            stamps = sorted(rng.randrange(span) for _ in range(rng.randrange(80)))
            pause = rng.randrange(4, span - 10)
            outage = (pause, pause + rng.randrange(1, 10)) if rng.randrange(3) == 0 else None
            target = rng.randrange(2, 18)
            traces.append((stamps, rng.randrange(2, 10), span, outage, target, target + rng.randrange(0, 6)))
        row = trial(traces, choices, candidate)
        references.append((row["reference"], row["baseline"], row["tail_rejected"]))
        hard_tail += row["tail_rejected"] > 0
        unreachable += row["reference"]["selected"] is None
        if candidate:
            matched += row["candidate"] == row["reference"]
            if row["candidate"]["selected"] is not None:
                recovered += row["baseline"]["selected"] is None
                fewer += row["baseline"]["selected"] is not None and row["candidate"]["empty_reads"] < row["baseline"]["empty_reads"]
    return dict(cases=count, matched=matched, fewer=fewer, recovered=recovered, unreachable=unreachable,
                hard_tail=hard_tail, reference_digest=sha256(as_json(references).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.queue_pace_selection import choose_cadence
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.queue_pace_selection":
            raise
        choose_cadence = None
    choices = tuple((mode, cap) for mode in ("fixed", "backoff") for cap in range(1, 9))
    rows = {name: trial(traces, choices, choose_cadence) for name, traces in fixtures().items()}
    rows["seeded"] = generated(contract["trials"], choices, choose_cadence)
    return rows


def compare(rows, baseline, contract):
    if not all(rows[name]["candidate"] == rows[name]["reference"]
               and baseline[name]["candidate"] is None
               and all(rows[name][key] == baseline[name][key] for key in ("reference", "baseline", "tail_rejected"))
               for name in contract["named"]):
        return False
    expected = rows["seeded"]
    return (
        rows["idle"]["candidate"]["selected"] == ["fixed", 8]
        and rows["tight-burst"]["candidate"]["selected"][0] == "backoff"
        and rows["outage-impossible"]["candidate"]["selected"] is None
        and rows["hard-tail"]["tail_rejected"] > 0
        and rows["restart-burst"]["candidate"]["selected"] is not None
        and expected["cases"] == expected["matched"] == contract["trials"]
        and all(expected[key] == baseline["seeded"][key] for key in ("reference_digest", "unreachable", "hard_tail"))
        and expected["fewer"] >= contract["minimum_fewer"]
        and expected["unreachable"] >= contract["minimum_unreachable"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
