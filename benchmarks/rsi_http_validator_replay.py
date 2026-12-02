"""Check offline revalidation replay against HTTP evidence and a list oracle."""

from copy import deepcopy
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import load

SUITE = "offline-http-validator-replay"
PROTOCOL = "rsi/http-validator-replay-protocol-v1.json"
HARNESS = "benchmarks/rsi_http_validator_replay.py"
HTTP_EVIDENCE = "rsi/evidence/bounded-first-read-http-validator.json"


def trace(rows, capacities=(0, 1, 2, 8)):
    return dict(version=1, capacities=list(capacities), requests=rows)


FIXTURES = {
    "warm": trace([[0, 2451, False]] + [[0, 2451, True]] * 29),
    "turnover": trace([[key, 1911, index >= 3] for index, key in enumerate([0, 1, 2] * 4)], (0, 2, 3)),
    "missing-version": trace([[7, 2451, False], [7, 2451, True], [None, 2451, True],
                              [None, 2451, True], [7, 2451, True]]),
    "known-delta": trace([[3, None, False], [3, 100, True], [None, 0, True]]),
    "unknown-delta": trace([[1, 25, False], [1, None, True], [None, 0, False]]),
    "zero-body": trace([[3, 0, False], [3, 0, True]]),
    "no-authority": trace([[None, 3, False], [None, 3, True], [None, None, False]]),
}
INVALID = [
    trace([]), trace([[0, 1, True]], (2, 2)),
    trace([[True, 1, True]]), trace([[0, False, True]]), trace([[0, 1, 1]]),
    trace([[0, 10**12 + 1, False]]), trace([[0, None, None]]), trace([[0, 1, False]] * 20001),
    dict(trace([[0, 1, True]]), raw_url="private-field"),
]


def quantity(sizes):
    total = sum(size for size in sizes if size is not None)
    unknown = len([size for size in sizes if size is None])
    return dict(bytes=None if unknown else total, known_bytes=total, unknown_responses=unknown)


def expected_work(rows, capacity):
    most_recent = []
    probe = hit = writes = evictions = peak = skipped = 0
    for key, _, current in rows:
        if not capacity or key is None:
            continue
        probe += 1
        if key in most_recent:
            hit += 1
            skipped += current
            most_recent.remove(key)
        else:
            writes += 1
            if len(most_recent) >= capacity:
                most_recent = most_recent[1:]
                evictions += 1
        most_recent.append(key)
        peak = max(peak, len(most_recent))
    return dict(capacity=capacity, renders=len(rows) - skipped, hashes=len(rows) - hit,
                lookups=probe, hits=hit, writes=writes, evictions=evictions, peak_entries=peak)


def oracle(raw):
    rows = raw["requests"]
    saved = [size for _, size, current in rows if current]
    sent = [size for _, size, current in rows if not current]
    return dict(version=1, kind="projected", requests=len(rows),
                full=dict(renders=len(rows), hashes=0, not_modified=0,
                          body=quantity([size for _, size, _ in rows])),
                conditional_after_render=dict(renders=len(rows), hashes=len(rows), not_modified=len(saved),
                                              body=quantity(sent)),
                avoided_body=quantity(saved),
                retained=[expected_work(rows, capacity) for capacity in raw["capacities"]])


def controls(replay):
    report = load(ROOT / HTTP_EVIDENCE)["rows"]
    output = {}
    for name, raw in FIXTURES.items():
        before = deepcopy(raw)
        result = replay(raw)
        http_case = {"warm": "warm", "turnover": "turnover", "missing-version": "metadata-gap"}.get(name)
        http_match = None
        if http_case:
            capacity = 2 if http_case == "turnover" else 8
            row = next(row for row in result["retained"] if row["capacity"] == capacity)
            evidence = report[http_case]
            http_match = (row["renders"] == evidence["retained"]["renders"]
                          and row["hashes"] == evidence["retained"]["hashes"]
                          and result["conditional_after_render"]["not_modified"] == evidence["late"]["unchanged"]
                          and result["conditional_after_render"]["body"]["bytes"] == evidence["late"]["received_bytes"])
        output[name] = dict(same=raw == before, oracle=result == oracle(raw), http=http_match,
                            summary=[result["full"]["body"]["bytes"], result["conditional_after_render"]["body"]["bytes"],
                                     result["avoided_body"]["bytes"], result["avoided_body"]["known_bytes"]])
    return output


def measure(contract):
    try:
        from engine.http_revalidation import replay_revalidation as replay
    except ModuleNotFoundError as error:
        if error.name != "engine.http_revalidation":
            raise
        replay = None
    rows = {key: None for key in contract["scenarios"]}
    if replay is None:
        return rows
    rows.update(controls(replay))
    invalid = 0
    for raw in INVALID:
        try:
            replay(raw)
        except ValueError:
            invalid += 1
    rows["invalid"] = invalid
    rng = Random(5242)
    matches = 0
    for _ in range(contract["trials"]):
        samples = [[rng.choice([None, 0, 1, 2, 3, 4]), rng.choice([None, 0, 100, 831]), rng.choice([True, False])]
                   for _ in range(rng.randrange(1, 41))]
        raw = trace(samples, tuple(sorted(rng.sample(range(12), 5))))
        matches += replay(raw) == oracle(raw)
    rows["seeded"] = dict(trials=contract["trials"], matches=matches)
    result = replay(trace([[index % 997, 1, index >= 997] for index in range(20000)], tuple(range(985, 1001))))
    rows["stress"] = dict(requests=result["requests"], count=len(result["retained"]),
                          serves=[result["retained"][i]["renders"] for i in (0, 12, -1)],
                          avoids=result["avoided_body"]["bytes"])
    return rows


def compare(rows, baseline, contract):
    return (all(item is None for item in baseline.values())
            and rows["seeded"]["trials"] == rows["seeded"]["matches"] == contract["trials"]
            and rows["invalid"] == contract["invalid"]
            and rows["stress"] == contract["stress"]
            and all(rows[key] == dict(same=True, oracle=True, http=True if key in contract["http"] else None,
                                      summary=value) for key, value in contract["examples"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(HTTP_EVIDENCE,))
