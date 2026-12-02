"""Compare empty queue reads and delivery freshness under bounded polling."""

from collections import deque
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "bounded-empty-queue-polling"
PROTOCOL = "rsi/empty-queue-pacing-protocol-v1.json"
HARNESS = "benchmarks/rsi_empty_queue_pacing.py"
FAST = 1
SLOW = 5


def execute(arrivals, *, cap, horizon, delay):
    ready, cursor, now = deque(), 0, 0
    receipts, waits = [], []
    empty = polls = 0
    while now < horizon or cursor < len(arrivals) or ready:
        while cursor < len(arrivals) and arrivals[cursor] <= now:
            ready.append((cursor, arrivals[cursor]))
            cursor += 1
        count = min(len(ready), cap)
        for _ in range(count):
            key, stamp = ready.popleft()
            receipts.append(key)
            waits.append(now - stamp)
        polls += 1
        empty += count == 0
        now += delay(count)
    return values(arrivals, receipts, waits, polls, empty)


def values(arrivals, receipts, waits, polls, empty):
    ordered = sorted(waits)
    rank = (95 * len(ordered) + 99) // 100
    return dict(committed=len(receipts), same=receipts == list(range(len(arrivals))), polls=polls, empty=empty,
                p95=ordered[rank - 1] if rank else 0, maximum=max(waits, default=0), sum_wait=sum(waits),
                queue_operations=3 * len(receipts) + empty)


def clock_oracle(arrivals, cap, horizon):
    waiting, receipts, waits = deque(), [], []
    next_check, empty, polls, prior = 0, 0, 0, FAST
    cursor = 0
    for now in range(horizon + SLOW * (len(arrivals) + 1)):
        while cursor < len(arrivals) and arrivals[cursor] == now:
            waiting.append((cursor, now))
            cursor += 1
        if now >= horizon and not waiting and cursor == len(arrivals):
            break
        if now != next_check:
            continue
        batch = [waiting.popleft() for _ in range(min(cap, len(waiting)))]
        polls += 1
        if batch:
            prior = FAST
            receipts.extend(index for index, _ in batch)
            waits.extend(now - ready for _, ready in batch)
        else:
            empty += 1
            prior = min(SLOW, prior * 2)
        next_check = now + prior
    return values(arrivals, receipts, waits, polls, empty)


def fixture(name):
    if name == "idle":
        return [], 4, 100
    if name == "isolated":
        return [1, 31, 61, 91], 4, 100
    if name == "burst":
        return [2] * 22 + [51] * 30, 5, 100
    if name == "steady":
        return list(range(100)), 5, 100
    if name == "initial-backlog":
        return [0] * 130, 8, 30
    if name == "near-cap":
        return [stamp for stamp in range(40) for _ in range(4)], 4, 40
    return [4, 5, 6, 7, 8, 9, 10], 2, 20


def sample(arrivals, cap, horizon, candidate):
    fast = execute(arrivals, cap=cap, horizon=horizon, delay=lambda _: FAST)
    slow = execute(arrivals, cap=cap, horizon=horizon, delay=lambda _: SLOW)
    reference = clock_oracle(arrivals, cap, horizon)
    trial = None
    if candidate:
        pace = candidate(FAST, SLOW)
        trial = execute(arrivals, cap=cap, horizon=horizon, delay=pace.after_poll)
    return dict(fast=fast, slow=slow, reference=reference, adaptive=trial)


def generated(trials, candidate):
    rng = Random(477928)
    matched = fewer_fast = fewer_slow = worse_fast = worse_slow = 0
    targets = []
    for _ in range(trials):
        span = rng.randrange(20, 80)
        stamps = sorted(rng.randrange(span) for _ in range(rng.randrange(60)))
        row = sample(stamps, rng.randrange(2, 8), span, candidate)
        targets.append(row["reference"])
        if candidate:
            adaptive = row["adaptive"]
            matched += adaptive == row["reference"] and adaptive["same"]
            fewer_fast += adaptive["empty"] < row["fast"]["empty"]
            fewer_slow += adaptive["empty"] < row["slow"]["empty"]
            worse_fast += adaptive["p95"] > row["fast"]["p95"]
            worse_slow += adaptive["p95"] > row["slow"]["p95"]
    return dict(cases=trials, matched=matched, fewer_fast=fewer_fast, fewer_slow=fewer_slow,
                worse_fast=worse_fast, worse_slow=worse_slow, targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.empty_queue_pacing import PollPace
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.empty_queue_pacing":
            raise
        PollPace = None
    rows = {name: sample(*fixture(name), PollPace) for name in contract["named"]}
    rows["seeded"] = generated(contract["trials"], PollPace)
    return rows


def compare(rows, baseline, contract):
    for name in contract["named"]:
        row, old = rows[name], baseline[name]
        if not (row["adaptive"] == row["reference"] and row["adaptive"]["same"]
                and all(row[key] == old[key] for key in ("reference", "fast", "slow"))
                and old["adaptive"] is None):
            return False
    idle, burst, seeded, old = rows["idle"], rows["burst"], rows["seeded"], baseline["seeded"]
    return (idle["adaptive"]["empty"] < idle["fast"]["empty"]
            and idle["adaptive"]["empty"] >= idle["slow"]["empty"]
            and burst["adaptive"]["p95"] < burst["slow"]["p95"]
            and seeded["cases"] == seeded["matched"] == contract["trials"]
            and seeded["targets"] == old["targets"]
            and seeded["fewer_fast"] >= contract["minimum_fewer"]
            and seeded["worse_fast"] >= contract["minimum_latency_tradeoffs"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
