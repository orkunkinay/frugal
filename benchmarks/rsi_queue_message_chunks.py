"""Exercise Cloudflare queue message chunking with partial sizing evidence."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "queue-per-message-chunk-accounting"
PROTOCOL = "rsi/queue-message-chunks-protocol-v1.json"
HARNESS = "benchmarks/rsi_queue_message_chunks.py"
STAGES = ("writes", "reads", "deletes")


def message(messages, payload, metadata=(0, 0), actions=(1, 1, 1)):
    cohort = dict(messages=messages, payload_bytes=payload, operations=dict(zip(STAGES, actions, strict=True)))
    if metadata is not None:
        cohort["metadata_bytes"] = dict(low=metadata[0], high=metadata[1])
    return cohort


def trace(cohorts, *, empty=0, coverage="complete"):
    return dict(version=1, scope="one-queue-account", coverage=coverage,
                cohorts=cohorts, empty_pull_reads=empty)


def fixture(name):
    document = trace([message(1, 63900, (99, 100))])
    if name == "uncertain-edge":
        document = trace([message(1, 63900, (100, 101))])
    elif name == "above-edge":
        document = trace([message(1, 63900, (101, 101))])
    elif name == "strict-distribution":
        document = trace([message(1, 63000), message(1, 65000)])
    elif name == "average-of-distribution":
        document = trace([message(2, 64000)])
    elif name == "batch-retry-and-poll":
        document = trace([message(10, 65000, (100, 100), (1, 2, 1))], empty=3)
    elif name == "expired-unread":
        document = trace([message(10, 65000, (100, 100), (1, 0, 1))])
    elif name == "unknown-metadata":
        document = trace([message(1, 63900, None)])
    elif name == "unknown-zero-actions":
        document = trace([message(1, 63900, None, (0, 0, 0))])
    elif name == "zero-size":
        document = trace([message(1, 0)])
    elif name == "missing-empty":
        del document["empty_pull_reads"]
    elif name == "partial":
        document["coverage"] = "partial"
    elif name == "reversed":
        document = trace([message(10, 5000, (101, 100))])
    elif name == "fractional":
        document = trace([message(10, "2.3")])
    elif name == "too-large":
        document = trace([message(1, 127999, (2, 7))])
    elif name == "clipped-to-limit":
        document = trace([message(1, 127999, (0, 7))])
    return document


def old_average(document):
    cohorts = document["cohorts"]
    if not all(isinstance(item["payload_bytes"], int) for item in cohorts):
        return None
    messages = sum(item["messages"] for item in cohorts)
    if not messages:
        return 0
    payload = sum(item["payload_bytes"] * item["messages"] for item in cohorts)
    normalized = max(1, (payload + messages * 64000 - 1) // (messages * 64000))
    occurrences = sum(item["messages"] * sum(item["operations"].values()) for item in cohorts)
    return normalized * occurrences + document.get("empty_pull_reads", 0)


def sample(name, implementation):
    document = fixture(name)
    baseline = old_average(document)
    if implementation is None:
        return dict(aggregate_average=baseline, operations=None)
    try:
        report = implementation(document)
    except ValueError as error:
        return dict(aggregate_average=baseline, operations={"error": str(error)})
    bounds = report["standard_operations_bounds"]
    return dict(aggregate_average=baseline, operations=[
        report["standard_operations"], bounds["low"], bounds["high"],
        [list(report["operations"][key].values()) for key in STAGES],
    ])


def generated(trials, implementation):
    rng = Random(997676)
    expected = []
    matches = 0
    for _ in range(trials):
        cohorts = []
        lo, hi = [], []
        for _ in range(rng.randrange(1, 8)):
            low = rng.randrange(49, 160)
            high = low + rng.randrange(8)
            payload = min(128000 - low, rng.choice((64000, 128000)) - rng.randrange(180))
            messages, *actions = [rng.randrange(6) for _ in range(4)]
            cohorts.append(message(messages, payload, (low, high), actions))
            operation_totals = []
            for metadata in range(low, min(high, 128000 - payload) + 1):
                units = len(range(0, payload + metadata, 64000))
                operation_totals.append(messages * units * sum(actions))
            lo.append(min(operation_totals))
            hi.append(max(operation_totals))
        empty = rng.randrange(5)
        value = (sum(lo) + empty, sum(hi) + empty)
        expected.append(value)
        if implementation is not None:
            output = implementation(trace(cohorts, empty=empty))
            b = output["standard_operations_bounds"]
            matches += (b["low"], b["high"]) == value
    return dict(cases=trials, matched=matches, targets=sha256(as_json(expected).encode()).hexdigest())


def measure(contract):
    try:
        from engine.queue_chunks import replay_queue_operations
    except ModuleNotFoundError as error:
        if error.name != "engine.queue_chunks":
            raise
        replay_queue_operations = None
    rows = {name: sample(name, replay_queue_operations) for name in contract["expected"]}
    rows["seeded"] = generated(contract["trials"], replay_queue_operations)
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name]["operations"] == expected and baseline[name]["operations"] is None
                and rows[name]["aggregate_average"] == baseline[name]["aggregate_average"]
                for name, expected in contract["expected"].items())
            and rows["strict-distribution"]["aggregate_average"] == rows["average-of-distribution"]["aggregate_average"]
            and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
