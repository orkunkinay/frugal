"""Replay matched Durable Object activity with and without standard socket holds."""

from decimal import Decimal
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "durable-object-duration-replay"
PROTOCOL = "rsi/durable-duration-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_duration.py"
FIELDS = ("activity", "standard_connections", "other_blockers", "extra_wake_work")


def object_spans(activity=(), standard=(), blockers=(), wake=()):
    return dict(zip(FIELDS, (None if spans is None else [list(span) for span in spans]
                             for spans in (activity, standard, blockers, wake)), strict=True))


def request(*objects, size=100):
    return dict(version=1, scope="synthetic-durable-object", window_ms=size, objects=list(objects))


def fixtures():
    active = [(0, 2)]
    hold = [(0, 100)]
    fixtures = {
        "overlap": request(object_spans([(0, 10), (5, 15)], [(0, 50)], [(30, 40)], [(15, 20)]),
                           object_spans([(10, 20)])),
        "idle-sockets": request(object_spans([(0, 2), (50, 52)], hold)),
        "shared-block": request(object_spans(active, [(0, 80)], hold)),
        "extra-wake": request(object_spans([(0, 5)], [(0, 5)], [], [(20, 40)])),
        "missing-standard": request(object_spans(active, None)),
        "missing-wake": request(object_spans(active, [(0, 15)], [], None)),
        "full-window": request(object_spans(active, None, hold, None)),
        "zero-objects": request(),
        "zero-span": request(object_spans([(5, 5)], [(0, 0)])),
        "bad-order": request(object_spans([(15, 3)])),
        "outside": request(object_spans([(0, 101)])),
        "private": request(dict(object_spans(active), object_id="should stay private")),
    }
    fixtures["cli"] = fixtures["idle-sockets"]
    return fixtures


def oracle(spec):
    size = spec["window_ms"]
    summaries = []
    for side in ("standard_connections", "extra_wake_work"):
        observed = maximum = unresolved = 0
        for obj in spec["objects"]:
            groups = [obj[key] for key in ("activity", "other_blockers", side)]
            points = {t for group in groups if group is not None for lo, hi in group for t in range(lo, hi)}
            known = len(points)
            maybe = size if None in groups else known
            observed += known
            maximum += maybe
            unresolved += known != maybe
        duration = None if observed != maximum else Decimal(observed) * Decimal("0.000128")
        summaries.append([observed, maximum, unresolved, None if duration is None else str(duration.normalize())])
    decline = (None if any(side[2] for side in summaries) else summaries[0][0] - summaries[1][0])
    return [spec["window_ms"], len(spec["objects"]), *summaries, decline]


def generated(seed, trials):
    random = Random(seed)
    for _ in range(trials):
        size = random.randrange(4, 45)
        objects = []
        for _ in range(random.randrange(1, 7)):
            groups = {}
            for key in FIELDS:
                groups[key] = (None if random.randrange(7) == 0 else
                               [sorted(random.choices(range(size + 1), k=2)) for _ in range(random.randrange(7))])
            objects.append(groups)
        yield request(*objects, size=size)


def summary(output):
    assert output["kind"] == "projected"
    arms = []
    for name in ("baseline", "candidate"):
        item = output[name]
        cost_units = item["duration_gb_s"]
        arms.append([item["known_ms"], item["possible_ms"], item["unresolved_objects"],
                     None if cost_units is None else str(Decimal(cost_units).normalize())])
    return [output["window_ms"], output["object_count"], *arms, output["saved_duration_ms"]]


def measure(contract):
    if not (ROOT / "engine/durable_duration.py").is_file():
        return dict.fromkeys(contract["scenarios"])
    from engine.durable_duration import replay_duration

    rows = {}
    for name, spec in fixtures().items():
        if name == "cli":
            with TemporaryDirectory() as directory:
                path = Path(directory) / "replay.json"
                path.write_text(as_json(spec), encoding="utf-8")
                result = subprocess.check_output([sys.executable, str(ROOT / "scripts/frugal.py"),
                                                  "replay-durable-duration", str(path)], timeout=15)
            rows[name] = summary(json.loads(result))
            continue
        try:
            result = replay_duration(spec)
        except ValueError:
            rows[name] = "invalid"
        else:
            rows[name] = summary(result)
    checked = [summary(replay_duration(spec)) == oracle(spec) for spec in generated(contract["seed"], contract["trials"])]
    rows["seeded"] = dict(cases=len(checked), matched=sum(checked))
    return rows


def compare(rows, previous, contract):
    return (all(value is None for value in previous.values()) and rows["seeded"] == dict.fromkeys(
            ("cases", "matched"), contract["trials"])
            and all(rows[name] == expected for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
