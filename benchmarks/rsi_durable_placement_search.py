"""Check an exhaustive-versus-reduced robust grouping search."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_durable_isolate_layout import canonical_layouts, samples, tick_layout
from benchmarks.rsi_durable_placement import FIXTURES

SUITE = "durable-object-placement-search"
PROTOCOL = "rsi/durable-placement-search-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_placement_search.py"
INPUTS = (
    "engine/durable_duration.py", "benchmarks/rsi_durable_placement.py", "benchmarks/rsi_durable_isolate_layout.py",
    "benchmarks/fixtures/durable_isolates.py", "benchmarks/fixtures/durable_placement.py",
)


def alternatives(jobs, groups, known_separate):
    mapped = [(groups[key], *rest) for key, *rest in jobs]
    keys = sorted(set(groups.values()))
    lane_options = ({key: key for key in keys},) if known_separate else canonical_layouts(keys)
    return [tick_layout(mapped, layout) for layout in lane_options]


def exhaustive(jobs, bound, known_separate):
    keys = sorted({row[0] for row in jobs})
    before = alternatives(jobs, {key: index for index, key in enumerate(keys)}, known_separate)
    replays = len(before)
    best = (0, 0)
    for partition in canonical_layouts(keys):
        if len(set(partition.values())) == len(keys):
            continue
        after = alternatives(jobs, partition, known_separate)
        replays += len(after)
        # Compare each cross-design pair directly. Isolate layouts may change after grouping.
        changes = [(a["active_ms"] - b["active_ms"],
                    max(max(0, new - old) for old, new in zip(a["latency_ms"], b["latency_ms"], strict=True)))
                   for a in before for b in after]
        saving = min(delta for delta, _ in changes)
        delay = max(extra for _, extra in changes)
        if saving > 0 and delay <= bound:
            best = max(best, (saving, -delay))
    return dict(saving_ms=best[0], delay_ms=-best[1], replays=replays)


def named_trials():
    for name, (jobs, limit) in FIXTURES.items():
        yield name, jobs, limit, False
    jobs, limit = FIXTURES["strict-overlap"]
    yield "certified-separate", jobs, limit, True


def measure(contract):
    if not (ROOT / "benchmarks/fixtures/durable_placement_search.py").exists():
        return dict.fromkeys(contract["scenarios"])
    from benchmarks.fixtures.durable_placement_search import choose_placement

    rows = {}
    for name, jobs, limit, separate in named_trials():
        rows[name] = dict(reference=exhaustive(jobs, limit, separate),
                          reduced=choose_placement(jobs, limit, separate))
    agree = old_replays = new_replays = positive = 0
    for jobs, bound in samples(contract["seed"], contract["trials"]):
        old, new = exhaustive(jobs, bound, False), choose_placement(jobs, bound, False)
        agree += all(old[key] == new[key] for key in ("saving_ms", "delay_ms"))
        old_replays += old["replays"]
        new_replays += new["replays"]
        positive += new["saving_ms"] > 0
    rows["generated"] = dict(agree=agree, old_replays=old_replays, new_replays=new_replays, positive=positive)
    return rows


def compare(rows, reference, contract):
    generated = rows["generated"]
    return (all(value is None for value in reference.values())
            and all(rows[name] == expected for name, expected in contract["expected"].items())
            and generated["agree"] == contract["trials"] and generated["positive"] >= contract["minimum_positive"]
            and generated["new_replays"] * contract["replay_factor"] <= generated["old_replays"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
