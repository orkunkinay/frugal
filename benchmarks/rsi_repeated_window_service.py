"""Compare optional service across repeated resource windows with a throughput gate."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "repeated-window-service-coverage"
PROTOCOL = "rsi/repeated-window-service-protocol-v1.json"
HARNESS = "benchmarks/rsi_repeated_window_service.py"


def fixtures():
    homogeneous = [(tenant, time, time, 1, 1, False) for time in range(12) for tenant in ("a", "b", "c")]
    follower = [("a", 0, 0, 1, 1, False), ("a", 1, 1, 2, 2, False),
                ("a", 1, 1, 1, 1, False), ("b", 1, 1, 2, 2, False)]
    anchored = homogeneous + [("m", time, time, 1, 1, True) for time in range(12)]
    cost = [("a", 0, 0, 1, 1, False), ("a", 1, 1, 1, 1, False), ("b", 1, 1, 2, 1, False)]
    expiry = [("a", 0, 0, 1, 1, False), ("a", 1, 1, 1, 1, False), ("b", 1, 2, 1, 1, False)]
    return {
        "persistent-contention": ([(1, 1)] * 12, homogeneous),
        "same-tick-only": ([(1, 1)], homogeneous[:3]),
        "mandatory-before-rotation": ([(2, 2)] * 12, anchored),
        "follower-cost": ([(1, 1), (3, 3)], follower),
        "different-cost": ([(1, 1), (2, 1)], cost),
        "different-deadline": ([(1, 1)] * 3, expiry),
    }


def same_class(job):
    return job[2:]


def oracle(budgets, jobs, *, rotate=False):
    done = set()
    counts = Counter({tenant: 0 for tenant, _, _, _, _, mandatory in jobs if not mandatory})
    recent = {}
    mandatory_receipts = []
    used = []
    for tick, (first_cap, second_cap) in enumerate(budgets):
        remaining = [first_cap, second_cap]
        while True:
            heads = []
            observed = set()
            for index, job in enumerate(jobs):
                tenant, start, deadline, first, second, mandatory = job
                if index in done or not start <= tick <= deadline:
                    continue
                stream = (tenant, mandatory)
                if stream in observed:
                    continue
                observed.add(stream)
                if first <= remaining[0] and second <= remaining[1]:
                    heads.append(index)
            if not heads:
                break
            index = min(heads, key=lambda ix: (not jobs[ix][-1], ix))
            if rotate and not jobs[index][-1]:
                comparable = [ix for ix in heads if same_class(jobs[ix]) == same_class(jobs[index])]
                index = min(comparable, key=lambda ix: (recent.get(jobs[ix][0], -1), ix))
            tenant, _, _, first, second, mandatory = jobs[index]
            done.add(index)
            remaining[0] -= first
            remaining[1] -= second
            if mandatory:
                mandatory_receipts.append([index, tick])
            else:
                recent[tenant] = len(done)
                counts[tenant] += 1
        used.append([first_cap - remaining[0], second_cap - remaining[1]])
    return dict(counts=dict(sorted(counts.items())), mandatory=mandatory_receipts, used=used,
                completed=len(done), missed=len(jobs) - len(done),
                minimum=min(counts.values(), default=0), distinct=sum(value > 0 for value in counts.values()))


def safe_choice(base, rotating):
    quality = (rotating["completed"] >= base["completed"] and rotating["mandatory"] == base["mandatory"]
               and all(all(a <= b for a, b in zip(cur, old, strict=True))
                       for cur, old in zip(rotating["used"], base["used"], strict=True)))
    change = (rotating["minimum"], rotating["distinct"]) > (base["minimum"], base["distinct"])
    return dict(arm="rotating" if quality and change else "fifo", rotations_fit=quality,
                outcome=rotating if quality and change else base)


def sample(budgets, jobs, choose):
    base = oracle(budgets, jobs)
    alternative = oracle(budgets, jobs, rotate=True)
    return dict(base=base, rotating=alternative, expected=safe_choice(base, alternative),
                proposed=choose(budgets, jobs) if choose else None)


def generated(count, choose):
    rng = Random(62592)
    broadens = adverse = accepted = matched = 0
    targets = []
    for _ in range(count):
        window = rng.randrange(3, 13)
        caps = [(rng.randrange(1, 5), rng.randrange(1, 5)) for _ in range(window)]
        jobs = []
        for tenant in range(rng.randrange(2, 6)):
            for _ in range(rng.randrange(1, 6)):
                tick = rng.randrange(window)
                due = rng.randrange(tick, window)
                jobs.append((str(tenant), tick, due, rng.randrange(1, 3), rng.randrange(1, 3), rng.randrange(10) == 0))
        jobs.sort(key=lambda job: job[1])
        result = sample(caps, jobs, choose)
        expected = result["expected"]
        targets.append(expected)
        broadens += result["rotating"]["distinct"] > result["base"]["distinct"]
        adverse += not expected["rotations_fit"]
        accepted += expected["arm"] == "rotating"
        if choose:
            matched += result["proposed"] == expected
    return dict(cases=count, matched=matched, accepted=accepted, broader_raw=broadens, adverse=adverse,
                digest=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.repeated_window_service import compare_service
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.repeated_window_service":
            raise
        compare_service = None
    rows = {name: sample(*case, compare_service) for name, case in fixtures().items()}
    rows["seeded"] = generated(contract["trials"], compare_service)
    return rows


def compare(rows, baseline, contract):
    if not all(rows[name]["proposed"] == baseline[name]["expected"] == rows[name]["expected"]
               and baseline[name]["proposed"] is None
               and all(rows[name][key] == baseline[name][key] for key in ("base", "rotating"))
               for name in contract["named"]):
        return False
    stable, adverse = rows["persistent-contention"], rows["follower-cost"]
    after, old = rows["seeded"], baseline["seeded"]
    return (stable["proposed"]["arm"] == "rotating" and stable["proposed"]["outcome"]["minimum"] == 4
            and stable["base"]["minimum"] == 0 and stable["proposed"]["outcome"]["completed"] == stable["base"]["completed"]
            and adverse["rotating"]["completed"] < adverse["base"]["completed"] and adverse["proposed"]["arm"] == "fifo"
            and rows["mandatory-before-rotation"]["proposed"]["outcome"]["mandatory"] == rows["mandatory-before-rotation"]["base"]["mandatory"]
            and after["cases"] == after["matched"] == old["cases"] == contract["trials"]
            and all(after[key] == old[key] for key in ("accepted", "broader_raw", "adverse", "digest"))
            and after["accepted"] >= contract["minimum_selected"] and after["adverse"] >= contract["minimum_adverse"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
