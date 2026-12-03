"""Compare outcome records and cumulative snapshots under matching delivery interruptions."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "cumulative-outcome-telemetry"
PROTOCOL = "rsi/cumulative-outcomes-protocol-v1.json"
HARNESS = "benchmarks/rsi_cumulative_outcomes.py"
KINDS = ("ok", "class-a", "auth", "other")


def records(streams):
    return [dict(source=source, generation=epoch, ordinal=ordinal, outcome=kind)
            for (source, epoch), events in streams.items()
            for ordinal, kind in enumerate(events, 1)]


def summary(events):
    count = Counter(event["outcome"] for event in events)
    return [count[kind] for kind in KINDS]


def length(rows):
    return sum(len(json.dumps(row, separators=(",", ":")).encode()) + 1 for row in rows)


def routes(name):
    if name == "seeded":
        random = Random(547360)
        for index in range(80):
            streams = {("worker", epoch): [random.choice(KINDS) for _ in range(random.randint(3, 32))]
                       for epoch in range(random.randint(1, 4))}
            losses = {("worker", 0): (1, 2)} if index % 2 else {}
            yield streams, losses, False, False
        return
    if name in {"warm", "early-loss"}:
        streams = {("worker", 0): list(KINDS) * 25}
    elif name == "sparse":
        streams = {("worker", 0): ["ok"]}
    else:
        streams = {("worker", 0): list(KINDS) * 2, ("worker", 1): list(reversed(KINDS)) * 2}
    losses = {"early-loss": {("worker", 0): (1, 2)}, "last-loss": {("worker", 1): (7, 8)},
              "restart-gap": {("worker", 0): (7, 8)}, "missing-epoch": {("worker", 0): (1, 8)}}
    yield streams, losses.get(name, {}), name == "duplicate-reorder", name == "conflict"


def baseline(streams, losses, duplicate):
    messages = records(streams)
    delivered = []
    for row in messages:
        bounds = losses.get((row["source"], row["generation"]))
        if not bounds or not bounds[0] <= row["ordinal"] <= bounds[1]:
            delivered.append(row)
    if duplicate:
        delivered = list(reversed(delivered)) + delivered[:2]
    unique = {(row["source"], row["generation"], row["ordinal"]): row for row in delivered}
    return dict(emitted=len(messages), bytes=length(messages), received=len(delivered),
                counts=summary(unique.values()), complete=len(unique) == len(messages))


def candidate(streams, losses, duplicate, conflict, name):
    try:
        from benchmarks.fixtures.cumulative_outcome_metrics import publish_snapshots, reconcile_snapshots
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.cumulative_outcome_metrics":
            raise
        return None
    messages = publish_snapshots(streams, KINDS, interval=2)
    delivered = []
    for row in messages:
        bounds = losses.get((row["source"], row["generation"]))
        if not bounds or not bounds[0] <= row["through"] <= bounds[1]:
            delivered.append(row)
    if duplicate:
        delivered = list(reversed(delivered)) + delivered[:2]
    if conflict:
        altered = dict(delivered[0], totals=[2, 0, 0, 0])
        delivered.append(altered)
    expected = {identity: len(outcomes) for identity, outcomes in streams.items()}
    if name == "unverified-closure":
        expected[("worker", 0)] = None
    result = reconcile_snapshots(delivered, expected, width=len(KINDS))
    return dict(result, emitted=len(messages), bytes=length(messages), received=len(delivered))


def evaluate(name):
    rows = []
    for streams, losses, duplicate, conflict in routes(name):
        before = baseline(streams, losses, duplicate)
        after = candidate(streams, losses, duplicate, conflict, name)
        truth = Counter(outcome for outcomes in streams.values() for outcome in outcomes)
        rows.append(dict(before=before, after=after, truth=[truth[kind] for kind in KINDS]))
    if name != "seeded":
        return rows[0]
    oracle = [row["truth"] for row in rows]
    old = [row["before"] for row in rows]
    new = [row["after"] for row in rows]
    return dict(cases=len(rows), target=sha256(as_json(oracle).encode()).hexdigest(),
                before=dict(exact=sum(row["complete"] and row["counts"] == truth for row, truth in zip(old, oracle)),
                            bytes=sum(row["bytes"] for row in old)),
                after=None if None in new else dict(exact=sum(row["complete"] and row["counts"] == truth
                                                            for row, truth in zip(new, oracle)),
                                                   bytes=sum(row["bytes"] for row in new)))


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline_rows, contract):
    if not all(dict(row, after=None) == baseline_rows[name] for name, row in rows.items()):
        return False
    for name, (counts, complete, conflict) in contract["expected"].items():
        row = rows[name]["after"]
        if (row["counts"], row["complete"], row["conflicts"]) != (counts, complete, conflict):
            return False
    return (rows["warm"]["after"]["bytes"] < rows["warm"]["before"]["bytes"]
            and rows["sparse"]["after"]["bytes"] > rows["sparse"]["before"]["bytes"]
            and rows["seeded"]["cases"] == rows["seeded"]["after"]["exact"] == contract["trials"]
            and rows["seeded"]["after"]["exact"] - rows["seeded"]["before"]["exact"] >= contract["minimum_recovered"]
            and rows["seeded"]["after"]["bytes"] < rows["seeded"]["before"]["bytes"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
