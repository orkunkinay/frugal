"""Compare the smallest global wait cap with independent exhaustive search."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_deadline_batches import CASES as REPLAY, optimum
from engine import batching
from engine.data import as_json

SUITE = "minimum-batch-wait-cap"
PROTOCOL = "rsi/batch-wait-cap-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_wait_cap.py"
INPUTS = ("benchmarks/rsi_deadline_batches.py",)


CASES = {
    "bursty-two": (*REPLAY["bursty"], 2),
    "skipped-count": (*REPLAY["bursty"], 3),
    "sparse-zero": (*REPLAY["sparse"], 3),
    "sparse-unreachable": (*REPLAY["sparse"], 2),
    "urgent": (*REPLAY["urgent"], 2),
    "empty": (*REPLAY["empty"], 0),
    "nonempty-zero": (*REPLAY["one-item"], 0),
    "already-ready": (*REPLAY["ready-burst"], 3),
    "wide-horizon": (2, [[0, 10**12], [10**12, 0]], 1),
    "max-jobs": (*REPLAY["max-jobs"], 625),
    "negative-target": (*REPLAY["urgent"], -1),
    "boolean-target": (*REPLAY["urgent"], False),
    "legacy": (*REPLAY["urgent"], None),
}


def observe(cap, jobs, wanted):
    raw = dict(version=1, batch_size=cap, jobs=jobs)
    ordinary = sha256(as_json(batching.replay_batches(raw)).encode()).hexdigest()
    if wanted is not None:
        raw["target_groups"] = wanted
    saved = deepcopy(raw)
    with patch.object(batching, "batch_schedule", wraps=batching.batch_schedule) as schedule:
        try:
            report = batching.replay_batches(raw)
        except ValueError as error:
            return dict(ordinary=ordinary, error=str(error), value=None, unchanged=raw == saved, calls=schedule.call_count)
    outcome = report.pop("target", None)
    value = None
    if outcome is not None:
        replay = outcome.get("replay") or {}
        value = [outcome["status"], outcome["minimum_wait_ms"], replay.get("groups"), replay.get("max_wait_ms")]
    same = ordinary == sha256(as_json(report).encode()).hexdigest()
    return dict(ordinary=ordinary, error=None, value=value, unchanged=raw == saved, legacy=same, calls=schedule.call_count)


def measure(contract):
    rows = {name: observe(*CASES[name]) for name in contract["scenarios"] if name != "seeded"}
    random = Random(805)
    seen = correct = 0
    for _ in range(contract["trials"]):
        jobs = []
        time = 0
        for _ in range(random.randrange(1, 15)):
            time += random.randrange(4)
            jobs.append([time, random.randrange(9)])
        cap, wanted = random.randrange(1, 8), random.randrange(len(jobs) + 1)
        expected = None
        for allowed in range(9):
            groups = optimum([(time, min(wait, allowed)) for time, wait in jobs], cap, True)
            if groups <= wanted:
                expected = [allowed, groups]
                break
        decision = observe(cap, jobs, wanted)["value"]
        if decision is not None:
            seen += 1
            correct += (decision[:3] == ["reachable", *expected] and decision[3] <= expected[0]
                        if expected is not None else decision == ["unreachable", None, None, None])
    rows["seeded"] = dict(seen=seen, correct=correct, trials=contract["trials"])
    return rows


def compare(rows, baseline, contract):
    state = rows["seeded"]
    return (baseline["seeded"]["seen"] == 0 and state["seen"] == state["correct"] == state["trials"] == contract["trials"]
            and all(row["ordinary"] == baseline[key]["ordinary"] and row["unchanged"] is True
                    and row["error"] == contract["errors"].get(key)
                    and (key in contract["errors"] or (row["legacy"] is True and row["value"] == contract["targets"].get(key)))
                    and row["calls"] <= contract["calls"].get(key, 10)
                    for key, row in rows.items() if key != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
