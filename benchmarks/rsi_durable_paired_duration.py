"""Check bounds that preserve shared unknown Durable Object wall-clock activity."""

from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_durable_duration import FIELDS, object_spans, request, summary
from engine.durable_duration import replay_duration

SUITE = "durable-object-paired-duration-bounds"
PROTOCOL = "rsi/durable-paired-duration-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_paired_duration.py"
INPUTS = ("benchmarks/rsi_durable_duration.py",)


def named():
    return {
        "shared-only": request(object_spans(None), size=10),
        "before-hold": request(object_spans(None, [(0, 6)]), size=10),
        "overlapping-extras": request(object_spans(None, [(0, 6)], wake=[(4, 9)]), size=10),
        "before-unknown": request(object_spans([(0, 2)], None, wake=[(4, 7)]), size=10),
        "share-and-wake-unknown": request(object_spans(None, [(0, 6)], wake=None), size=10),
        "both-extras-unknown": request(object_spans([(0, 2)], None, wake=None), size=10),
        "exact": request(object_spans([(0, 4)], [(0, 9)]), size=10),
        "multiple": request(object_spans(None, [(0, 6)]), object_spans(None, [(0, 6)], wake=[(4, 9)]), size=10),
    }


def mask(spans):
    result = 0
    for low, high in spans or ():
        for position in range(low, high):
            result |= 1 << position
    return result


def oracle(spec):
    limit = 1 << spec["window_ms"]
    low = high = 0
    for obj in spec["objects"]:
        active, standard, blockers, wake = (obj[name] for name in FIELDS)
        common = mask(active) | mask(blockers)
        standard_mask, wake_mask = mask(standard), mask(wake)
        unknown_common = range(limit) if active is None or blockers is None else (0,)
        unknown_standard = range(limit) if standard is None else (0,)
        unknown_wake = range(limit) if wake is None else (0,)
        choices = [(common | shared | standard_mask | before).bit_count() - (common | shared | wake_mask | after).bit_count()
                   for shared, before, after in product(unknown_common, unknown_standard, unknown_wake)]
        low += min(choices)
        high += max(choices)
    return [low, high]


def measured(spec, *, reference_bounds):
    report = replay_duration(spec)
    before, after = (report[side] for side in ("baseline", "candidate"))
    independent = [before["known_ms"] - after["possible_ms"], before["possible_ms"] - after["known_ms"]]
    bounds = report.get("saved_duration_bounds_ms")
    return dict(arms=summary(report), independent=independent, oracle=reference_bounds,
                paired=[bounds["low"], bounds["high"]] if bounds is not None else None)


def generated(seed, trials):
    random = Random(seed)
    for _ in range(trials):
        size = random.randrange(2, 6)
        objects = []
        for _ in range(random.randrange(1, 4)):
            groups = {}
            for field in FIELDS:
                groups[field] = (None if random.randrange(3) == 0 else
                                 [sorted(random.choices(range(size + 1), k=2)) for _ in range(random.randrange(4))])
            objects.append(groups)
        yield request(*objects, size=size)


def measure(contract):
    rows = {}
    for name, spec in named().items():
        rows[name] = measured(spec, reference_bounds=oracle(spec))
    seeded = dict(cases=0, matched=0, tightened=0, narrower_ms=0)
    for spec in generated(contract["seed"], contract["trials"]):
        seeded["cases"] += 1
        row = measured(spec, reference_bounds=oracle(spec))
        if row["paired"] is not None:
            seeded["matched"] += row["paired"] == row["oracle"]
            old, new = row["independent"], row["paired"]
            seeded["tightened"] += new[0] > old[0] or new[1] < old[1]
            seeded["narrower_ms"] += (old[1] - old[0]) - (new[1] - new[0])
    rows["seeded"] = seeded
    return rows


def compare(rows, baseline, contract):
    for name, bounds in contract["expected"].items():
        row, previous = rows[name], baseline[name]
        if row != dict(previous, paired=bounds) or previous["paired"] is not None or row["oracle"] != bounds:
            return False
    seeded, prior = rows["seeded"], baseline["seeded"]
    return (seeded["cases"] == prior["cases"] == seeded["matched"] == contract["trials"]
            and seeded["tightened"] >= contract["minimum_tightened"] and seeded["narrower_ms"] > 0)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
