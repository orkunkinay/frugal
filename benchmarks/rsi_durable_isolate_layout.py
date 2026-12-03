"""Check placement conclusions against every small existing isolate layout."""

from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_durable_placement import FIXTURES

SUITE = "durable-object-isolate-layout-bounds"
PROTOCOL = "rsi/durable-isolate-layout-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_isolate_layout.py"


def tick_layout(jobs, layout, *, grouped=False):
    occupied = {key: set() for key in layout}
    ends = {}
    for lane in set(layout.values()):
        rows = {index: job for index, job in enumerate(jobs) if layout[job[0]] == lane}
        queue = {index: (job[1], False) for index, job in rows.items()}
        starts = {}
        now = remaining = 0
        while queue or remaining:
            if not remaining:
                ready = [(time, index, second) for index, (time, second) in queue.items() if time <= now]
                if ready:
                    _, running, second = min(ready)
                    queue.pop(running)
                    _, _, first, waiting, post = rows[running]
                    if not second:
                        starts[running] = now
                    remaining = post if second else first if waiting else first + post
            now += 1
            if not remaining:
                continue
            remaining -= 1
            if not remaining:
                key, _, _, waiting, _ = rows[running]
                if not second and waiting:
                    queue[running] = (now + waiting, True)
                else:
                    occupied[next(iter(occupied)) if grouped else key].update(range(starts.pop(running), now))
                    ends[running] = now
    return dict(active_ms=sum(len(span) for span in occupied.values()),
                latency_ms=[ends[index] - row[1] for index, row in enumerate(jobs)])


def canonical_layouts(keys):
    for row in product(range(len(keys)), repeat=len(keys)):
        known = []
        for lane in row:
            if lane not in known:
                known.append(lane)
        if known == list(range(len(known))):
            yield dict(zip(keys, row, strict=True))


def points(jobs, grouped, layouts):
    for layout in layouts:
        before = tick_layout(jobs, layout)
        delay = max((new - old for new, old in zip(grouped["latency_ms"], before["latency_ms"], strict=True)), default=0)
        yield before["active_ms"] - grouped["active_ms"], delay


def replay_all(jobs, constraint):
    keys = sorted({row[0] for row in jobs})
    shared = dict.fromkeys(keys, 0)
    spread = {key: index for index, key in enumerate(keys)}
    grouped = tick_layout(jobs, shared, grouped=True)
    extremes = list(points(jobs, grouped, (spread, shared)))
    observed = list(points(jobs, grouped, canonical_layouts(keys)))

    def summary(outcomes):
        savings = [item[0] for item in outcomes]
        delays = [item[1] for item in outcomes]
        return dict(saved_active_ms=[min(savings), max(savings)], delay_ms=[min(delays), max(delays)],
                    approved=min(savings) > 0 and max(delays) <= constraint)

    return dict(layouts=len(observed), grouped=grouped, extremes=summary(extremes), all_layouts=summary(observed))


def samples(seed, trials):
    rng = Random(seed)
    for _ in range(trials):
        jobs = [(key, rng.randrange(15), rng.randrange(1, 8), rng.randrange(12), rng.randrange(1, 8))
                for key in "abcd"]
        jobs.extend((rng.choice("abcd"), rng.randrange(15), rng.randrange(1, 8), rng.randrange(12), rng.randrange(1, 8))
                    for _ in range(rng.randrange(6)))
        yield jobs, rng.randrange(0, 15)


def measure(contract):
    if not (ROOT / "benchmarks/fixtures/durable_isolates.py").exists():
        return dict.fromkeys(contract["scenarios"])
    from benchmarks.fixtures.durable_isolates import compare_isolate_layouts

    selected = {name: FIXTURES[name] for name in ("overlap", "strict-overlap", "cpu", "queueing", "staggered", "one-object")}
    selected["missed-approval"] = (contract["counterexample"], contract["limit"])
    rows = {name: compare_isolate_layouts(jobs, max_added) for name, (jobs, max_added) in selected.items()}
    cases = [replay_all(jobs, max_added) for jobs, max_added in selected.values()]
    if list(rows.values()) != cases:
        raise ValueError("named scheduler outcomes differ from the time-step reference")
    try:
        compare_isolate_layouts([(str(index), 0, 1, 1, 1) for index in range(7)], 3)
    except ValueError:
        rows["capacity"] = "limited"
    else:
        rows["capacity"] = "uncapped"
    matched = misses = approvals = expanded = random_misses = 0
    for jobs, bound in samples(contract["seed"], contract["trials"]):
        reference = replay_all(jobs, bound)
        result = compare_isolate_layouts(jobs, bound)
        matched += result == reference
        extremes, complete = result["extremes"], result["all_layouts"]
        expanded += extremes["delay_ms"] != complete["delay_ms"] or extremes["saved_active_ms"] != complete["saved_active_ms"]
        random_misses += extremes["approved"] and not complete["approved"]
        misses += extremes["saved_active_ms"][0] > 0 and complete["delay_ms"][1] > extremes["delay_ms"][1]
        approvals += complete["approved"]
    rows["generated"] = dict(matched=matched, misleading_at_boundary=misses, random_limit_misses=random_misses,
                             expanded_ranges=expanded, robust_approvals=approvals)
    return rows


def compare(rows, reference, contract):
    return (all(row is None for row in reference.values())
            and rows["generated"]["matched"] == contract["trials"]
            and rows["generated"]["misleading_at_boundary"] >= contract["minimum_misses"]
            and rows["generated"]["robust_approvals"] >= contract["minimum_approvals"]
            and rows["generated"]["expanded_ranges"] >= contract["minimum_expanded"]
            and all(rows[name] == expected for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__,
        inputs=("engine/durable_duration.py", "benchmarks/rsi_durable_placement.py"))
