"""Compare optional batch ordering while preserving useful work and mandatory effects."""

from collections import defaultdict
from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from random import Random
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from runtime.governor import Governor

SUITE = "bounded-batch-service-coverage"
PROTOCOL = "rsi/batch-service-coverage-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_service_coverage.py"
POLICIES = ("fifo", "round", "dominant")


def test_case(name):
    small = ("a", 1, 1, False)
    other = ("b", 1, 1, False)
    if name == "broadens":
        return (8, 8), [small] * 8 + [other, ("c", 1, 1, False)]
    if name == "throughput-tradeoff":
        return (8, 8), [small] * 8 + [("b", 6, 6, False)]
    if name == "mandatory":
        return (8, 8), [small] * 7 + [other] + [("m", 3, 3, True), ("m", 1, 1, True)]
    if name == "complementary":
        parts = [("a", 3, 1, False)] * 4 + [("b", 1, 3, False)] * 4 + [("c", 1, 1, False)] * 2
        return (12, 12), parts
    if name == "resource-balanced":
        return (17, 17), [("a", 2, 5, False), ("a", 2, 5, False), ("a", 4, 3, False),
                          ("b", 4, 3, False), ("b", 5, 4, False), ("b", 3, 5, False),
                          ("c", 1, 2, False), ("c", 2, 3, False)]
    if name == "no-skipping":
        return (8, 8), [("a", 9, 2, False), small, small, other, other]
    if name == "fully-covered":
        return (9, 9), [small, small, other, other]
    return (8, 8), [("m", 9, 2, True), small, other]


def reference(budget, jobs, policy):
    remaining = list(budget)
    chosen = []
    users = defaultdict(list)
    usage = defaultdict(lambda: [0, 0])
    for ix, (tenant, first, second, essential) in enumerate(jobs):
        if not essential:
            users[tenant].append(ix)
            continue
        if any(need > left for need, left in zip((first, second), remaining, strict=True)):
            return None
        remaining = [left - need for need, left in zip((first, second), remaining, strict=True)]
        chosen.append(ix)
    receipt = len(chosen)
    served = defaultdict(int)
    while True:
        options = []
        for tenant, stream in users.items():
            seen = served[tenant]
            if seen == len(stream):
                continue
            ix = stream[seen]
            _, first, second, _ = jobs[ix]
            if all(need <= left for need, left in zip((first, second), remaining, strict=True)):
                score = 0
                if policy == "round":
                    score = seen
                if policy == "dominant":
                    score = max(Fraction(value, cap) for value, cap in zip(usage[tenant], budget, strict=True))
                options.append((score, ix))
        if not options:
            break
        _, ix = min(options)
        tenant, first, second, _ = jobs[ix]
        for dim, amount in enumerate((first, second)):
            usage[tenant][dim] += amount
            remaining[dim] -= amount
        served[tenant] += 1
        chosen.append(ix)
    return dict(order=chosen, mandatory=chosen[:receipt], optional=len(chosen) - receipt,
                served=sum(count > 0 for count in served.values()), used=[cap - left for cap, left in zip(budget, remaining, strict=True)])


def selected(budget, jobs):
    controls = {policy: reference(budget, jobs, policy) for policy in POLICIES}
    baseline = controls["fifo"]
    if baseline is None:
        return controls, None
    best = max((name for name in POLICIES if controls[name]["optional"] >= baseline["optional"]),
               key=lambda name: (controls[name]["served"], controls[name]["optional"]))
    return controls, dict(policy=best, **controls[best])


def in_ledger(budget, jobs, picked):
    if picked is None:
        return None
    if not picked["order"]:
        return picked["used"] == [0, 0]
    caps = dict(zip(("cpu", "bytes"), budget, strict=True))
    data = dict(version=1, start=1, end=20, budget=caps, reserve=dict.fromkeys(caps, 0), burst=caps,
                operations={f"item-{i}": {"run": {"priority": "essential" if job[3] else "optional",
                                                  "cost": dict(zip(caps, job[1:3], strict=True))}}
                            for i, job in enumerate(jobs)})
    with TemporaryDirectory(prefix="frugal-batch-coverage-") as folder:
        guard = Governor(Path(folder) / "ledger.sqlite", data, clock=lambda: 10)
        requested = [(f"item-{ix}", f"stable-id-{ix}") for ix in picked["order"]]
        answers = guard.admit_batch(requested)
        if any(answer.status != "admitted" for answer in answers):
            return False
        charges = [(answer.receipt, data["operations"][item]["run"]["cost"])
                   for answer, (item, _) in zip(answers, requested, strict=True)]
        guard.settle_batch(charges)
        with guard.transaction() as execute:
            total, _, frozen = guard.state(execute)
        return not frozen and list(total.values()) == picked["used"]


def rollup(trials, candidate):
    rng = Random(296841)
    improved = retained = matched = comparator_lost = impossible = dominant_wins = 0
    expected_results = []
    for _ in range(trials):
        by_user = [[(chr(97 + owner), rng.randrange(1, 6), rng.randrange(1, 6), False)
                    for _ in range(rng.randrange(1, 6))] for owner in range(rng.randrange(2, 6))]
        jobs = sum(by_user, [])
        if rng.randrange(2):
            jobs.append(("must", rng.randrange(1, 7), rng.randrange(1, 7), True))
        if rng.randrange(3) == 0:
            rng.shuffle(jobs)
        budget = rng.randrange(5, 20), rng.randrange(5, 20)
        controls, expected = selected(budget, jobs)
        expected_results.append(expected)
        if expected is None:
            impossible += 1
        else:
            base = controls["fifo"]
            improved += expected["served"] > base["served"]
            dominant_wins += expected["policy"] == "dominant"
            retained += expected["optional"] >= base["optional"]
            comparator_lost += min(control["optional"] for control in controls.values()) < base["optional"]
        if candidate:
            matched += candidate(budget, jobs) == expected
    return dict(cases=trials, matched=matched, improved_coverage=improved, retained_completions=retained,
                alternate_loses_work=comparator_lost, mandatory_impossible=impossible, dominant_wins=dominant_wins,
                targets=sha256(as_json(expected_results).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.batch_service_coverage import select_batch
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.batch_service_coverage":
            raise
        select_batch = None
    rows = {}
    for name in contract["named"]:
        budget, jobs = test_case(name)
        control, expected = selected(budget, jobs)
        proposed = select_batch(budget, jobs) if select_batch else None
        rows[name] = dict(baselines=control, expected=expected, proposed=proposed, observed=in_ledger(budget, jobs, proposed))
    rows["seeded"] = rollup(contract["trials"], select_batch)
    return rows


def compare(rows, before, contract):
    for name in contract["named"]:
        row, baseline = rows[name], before[name]
        if not (row["proposed"] == row["expected"] == baseline["expected"]
                and row["baselines"] == baseline["baselines"]
                and baseline["proposed"] is None and baseline["observed"] is None
                and row["observed"] is (None if row["proposed"] is None else True)):
            return False
    seed, old = rows["seeded"], before["seeded"]
    return (
        rows["broadens"]["proposed"]["served"] == 3 > rows["broadens"]["baselines"]["fifo"]["served"]
        and rows["throughput-tradeoff"]["proposed"]["policy"] == "fifo"
        and rows["mandatory"]["proposed"]["mandatory"] == [8, 9]
        and rows["mandatory-impossible"]["proposed"] is None
        and rows["resource-balanced"]["proposed"]["policy"] == "dominant"
        and seed["cases"] == seed["matched"] == contract["trials"] == old["cases"]
        and all(seed[key] == old[key] for key in ("targets", "improved_coverage", "retained_completions",
                                                  "alternate_loses_work", "mandatory_impossible", "dominant_wins"))
        and seed["retained_completions"] == seed["cases"] - seed["mandatory_impossible"]
        and seed["improved_coverage"] >= contract["minimum_broader"]
        and seed["alternate_loses_work"] >= contract["minimum_adverse"]
        and seed["dominant_wins"] >= contract["minimum_dominant"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
