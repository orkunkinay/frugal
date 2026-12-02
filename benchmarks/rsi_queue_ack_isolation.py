"""Compare whole-batch retry with acknowledging durable individual effects."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine.queue_chunks import replay_queue_operations

SUITE = "queue-durable-per-message-ack"
PROTOCOL = "rsi/queue-ack-isolation-protocol-v1.json"
HARNESS = "benchmarks/rsi_queue_ack_isolation.py"


class Retry(Exception):
    pass


class Delivery:
    def __init__(self, key):
        self.key = key
        self.acknowledged = False

    def ack(self):
        self.acknowledged = True


def batch_ack(deliveries, perform):
    for delivery in deliveries:
        perform(delivery)
    for delivery in deliveries:
        delivery.ack()


def simulate(sizes, fault, after_commit, handler):
    pending = list(range(len(sizes)))
    durable = {}
    applied = Counter()
    reads = Counter()
    acknowledged = []
    failures = handled = invocations = 0
    order_ok = True

    def perform(delivery):
        nonlocal failures, handled
        key = delivery.key
        handled += 1
        error = key == fault and not failures
        if error and not after_commit:
            failures += 1
            raise Retry()
        if key not in durable:
            durable[key] = sizes[key] * 7
            applied[key] += 1
        if error:
            failures += 1
            raise Retry()

    while pending and invocations < 3:
        invocations += 1
        sending = [Delivery(key) for key in pending]
        reads.update(pending)
        try:
            handler(sending, perform)
        except Retry:
            pass
        next_round = []
        for delivery in sending:
            if delivery.acknowledged:
                order_ok &= delivery.key in durable
                acknowledged.append(delivery.key)
            else:
                next_round.append(delivery.key)
        pending = next_round
    cohorts = [dict(messages=1, payload_bytes=size, metadata_bytes=dict(low=0, high=0),
                    operations=dict(writes=1, reads=reads[index], deletes=int(index in acknowledged)))
               for index, size in enumerate(sizes)]
    bill = replay_queue_operations(dict(version=1, scope="queue-replay", coverage="complete",
                                        empty_pull_reads=0, cohorts=cohorts))
    return dict(reads=sum(reads.values()), billed_reads=bill["operations"]["reads"]["low"],
                queue_operations=bill["standard_operations"], handler_calls=handled, invocations=invocations,
                completed=(not pending and acknowledged == list(range(len(sizes))) and order_ok
                           and sorted(applied.values()) == [1] * len(sizes)),
                final_state=sha256(as_json({str(k): v for k, v in durable.items()}).encode()).hexdigest())


def fixture(name):
    if name == "early":
        return [100] * 10, 0, False
    if name == "late":
        return [100] * 10, 8, False
    if name == "after-commit":
        return [100] * 10, 8, True
    if name == "mixed-sizes":
        return [65000, 65000, 100, 65500], 3, True
    if name == "healthy":
        return [100] * 10, None, False
    return [], None, False


def generated(trials, candidate):
    rng = Random(80398)
    matches = reduced = 0
    target = []
    for _ in range(trials):
        sizes = [rng.choice((500, 64000, 64001, 127999)) for _ in range(rng.randrange(1, 21))]
        failure = rng.randrange(len(sizes))
        after = rng.choice((False, True))
        old = simulate(sizes, failure, after, batch_ack)
        saving = sum(1 if size <= 64000 else 2 for size in sizes[:failure])
        target.append([old["queue_operations"], saving, old["final_state"]])
        if candidate is not None:
            new = simulate(sizes, failure, after, candidate)
            matches += (new["completed"] and old["completed"] and
                        new["final_state"] == old["final_state"] and new["invocations"] == old["invocations"]
                        and new["reads"] == old["reads"] - failure
                        and new["handler_calls"] == old["handler_calls"] - failure
                        and new["billed_reads"] == old["billed_reads"] - saving
                        and new["queue_operations"] == old["queue_operations"] - saving)
            reduced += new["queue_operations"] < old["queue_operations"]
    return dict(cases=trials, matched=matches, reduced=reduced, targets=sha256(as_json(target).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.queue_ack_isolation import acknowledge_durable_messages
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.queue_ack_isolation":
            raise
        acknowledge_durable_messages = None
    rows = {}
    for name in contract["expected"]:
        inputs = fixture(name)
        rows[name] = dict(whole=simulate(*inputs, batch_ack),
                          individual=None if acknowledge_durable_messages is None else
                          simulate(*inputs, acknowledge_durable_messages))
    rows["seeded"] = generated(contract["trials"], acknowledge_durable_messages)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row, previous = rows[name], baseline[name]
        whole, individual = row["whole"], row["individual"]
        if (previous["individual"] is not None or whole != previous["whole"] or not individual["completed"]
                or not whole["completed"] or individual["final_state"] != whole["final_state"]
                or individual["invocations"] != whole["invocations"]
                or [whole["billed_reads"], individual["billed_reads"], whole["queue_operations"],
                    individual["queue_operations"], whole["handler_calls"], individual["handler_calls"]] != expected):
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (row["cases"] == row["matched"] == contract["trials"] and old["matched"] == 0
            and row["targets"] == old["targets"] and contract["minimum_reductions"] <= row["reduced"] <= row["cases"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
