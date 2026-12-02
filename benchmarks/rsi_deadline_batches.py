"""Check FIFO batching delay limits against an independent partition oracle."""

from copy import deepcopy
from importlib import import_module
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run

SUITE = "deadline-aware-ledger-batch-replay"
PROTOCOL = "rsi/deadline-batch-protocol-v1.json"
HARNESS = "benchmarks/rsi_deadline_batches.py"


CASES = {
    "bursty": (4, [[time, 10] for time in (0, 1, 2, 3, 9, 10, 11, 12)]),
    "sparse": (4, [[time, 5] for time in (0, 10, 20)]),
    "urgent": (4, [[0, 10], [2, 10], [3, 0], [4, 10], [5, 0]]),
    "ready-burst": (3, [[10, 20] for _ in range(7)]),
    "included-at-deadline": (3, [[1, 2], [3, 1], [3, 0], [4, 0]]),
    "one-item": (1, [[0, 5], [0, 2], [10, 15]]),
    "empty": (8, []),
    "large-gap": (8, [[0, 1], [10**12, 2]]),
    "bad-order": (4, [[2, 1], [1, 1]]),
    "negative-delay": (4, [[0, -1]]),
    "boolean-time": (4, [[True, 1]]),
    "bad-cap": (33, [[0, 0]]),
    "oversize": (4, [[0, 0]] * 20001),
    "max-jobs": (32, [[index, 31] for index in range(20000)]),
}


def optimum(jobs, cap, allow_wait):
    """Enumerate every possible final segment and solve for its best prefix."""
    prefix = [0] + [len(jobs) + 1] * len(jobs)
    for stop in range(1, len(jobs) + 1):
        latest_arrival = jobs[stop - 1][0]
        for start in range(max(0, stop - cap), stop):
            if all(latest_arrival <= arrival + (wait if allow_wait else 0) for arrival, wait in jobs[start:stop]):
                prefix[stop] = min(prefix[stop], prefix[start] + 1)
    return prefix[-1]


def matches_schedule(groups, jobs, cap, allowed):
    scheduled = [index for start, stop, _ in groups for index in range(start, stop)]
    return (scheduled == list(range(len(jobs))) and all(1 <= stop - start <= cap and all(
        jobs[index][0] <= dispatch <= jobs[index][0] + (jobs[index][1] if allowed else 0)
        for index in range(start, stop)) for start, stop, dispatch in groups)
        and all(left[2] <= right[2] for left, right in zip(groups, groups[1:])))


def observe(module, name, cap, jobs):
    data = dict(version=1, batch_size=cap, jobs=jobs)
    saved = deepcopy(data)
    if module is None:
        return dict(available=False, meaning=None, error=None, unchanged=data == saved)
    try:
        report = module.replay_batches(data)
    except ValueError as error:
        return dict(available=True, meaning=None, error=str(error), unchanged=data == saved)
    groups = [list(module.batch_schedule([(at, at + wait) for at, wait in jobs], cap, allow_wait=allow))
              for allow in (False, True)]
    summaries = [report[key] for key in ("immediate", "deadline_aware")]
    checks = all(matches_schedule(plan, jobs, cap, allowed) and summary["groups"] == len(plan)
                 and (name == "max-jobs" or len(plan) == optimum(jobs, cap, allowed))
                 for plan, summary, allowed in zip(groups, summaries, (False, True), strict=True))
    meaning = [[item[key] for key in ("groups", "max_wait_ms", "p95_wait_ms", "total_wait_ms", "largest_group")]
               for item in summaries]
    return dict(available=True, meaning=meaning, error=None, unchanged=data == saved,
                checks=checks, compact=len(str(report)) < 1500,
                kind=report["kind"], jobs=report["jobs"], avoided=report["groups_avoided"])


def measure(contract):
    try:
        module = import_module("engine.batching")
    except ModuleNotFoundError:
        module = None
    rows = {name: observe(module, name, *CASES[name]) for name in contract["scenarios"] if name != "seeded"}
    random = Random(773)
    successes = 0
    for _ in range(contract["seeded_trials"]):
        at = 0
        jobs = []
        for _ in range(random.randint(1, 14)):
            at += random.randrange(4)
            jobs.append([at, random.randrange(10)])
        row = observe(module, "seeded", random.randint(1, 7), jobs)
        successes += row.get("checks", False)
    rows["seeded"] = dict(available=module is not None, successes=successes, trials=contract["seeded_trials"])
    return rows


def compare(rows, baseline, contract):
    return (rows["seeded"]["successes"] == rows["seeded"]["trials"] == contract["seeded_trials"]
            and all(row["available"] is True and baseline[key]["available"] is False for key, row in rows.items())
            and all(row["unchanged"] is True and row["error"] == contract["errors"].get(key)
                    and (key in contract["errors"] or (row["checks"] is True and row["compact"] is True
                         and row["kind"] == "simulation" and row["meaning"] == contract["targets"][key]
                         and row["avoided"] == max(0, row["meaning"][0][0] - row["meaning"][1][0])))
                    for key, row in rows.items() if key != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
