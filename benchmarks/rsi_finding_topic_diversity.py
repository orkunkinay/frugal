"""Keep repeated high-ranked findings from hiding distinct cost guidance."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from scripts.rsi import retrieve_from_scan

SUITE = "bounded-finding-topic-diversity"
PROTOCOL = "rsi/finding-topic-diversity-protocol-v1.json"
HARNESS = "benchmarks/rsi_finding_topic_diversity.py"
TOPICS = {
    "loop-query": {"analysis", "database"},
    "wildcard-select": {"database", "bandwidth"},
    "eager-async-gather": {"asyncio", "overhead"},
    "embedded-wildcard-select": {"database", "bandwidth"},
    "exact-row-count": {"database", "overhead"},
    "dynamic-page": {"architecture", "caching"},
    "cache-bypass": {"caching", "freshness"},
    "network-timer": {"traffic", "overhead"},
    "unbounded-loop": {"reliability", "overhead"},
    "provider-call": {"ai"},
}
LESSONS = {
    "aa-ai": ["ai"],
    "bb-cache": ["caching"],
    "cc-database": ["database"],
}
KNOWLEDGE = dict(version=1, entries={
    key: dict(tags=tags, status="validated", lesson="local guidance fixture", requires_evidence_topics=tags)
    for key, tags in LESSONS.items()
})


class Reads(list):
    inspected = 0

    def __getitem__(self, key):
        result = super().__getitem__(key)
        if isinstance(key, slice):
            self.inspected += len(result)
        else:
            self.inspected += 1
        return result

    def __iter__(self):
        for row in super().__iter__():
            self.inspected += 1
            yield row


def fixture(name):
    cached = "cache-bypass"
    call = "provider-call"
    if name == "repeat":
        return [cached] * 12 + [call, "loop-query"]
    if name == "last-in-cap":
        return [cached] * 63 + [call]
    if name == "beyond-cap":
        return [cached] * 64 + [call]
    if name == "unrecognized":
        return [None, "missing"] * 9 + [call]
    if name == "common-prefix":
        return [cached, call, "loop-query"]
    if name == "same-topics":
        return ["wildcard-select", "embedded-wildcard-select"] * 6 + [call]
    if name == "eight-contributions":
        return ["loop-query", "wildcard-select", "eager-async-gather", "dynamic-page", "cache-bypass",
                "network-timer", "unbounded-loop", "provider-call", None, "image-transform"]
    return []


def row_for(finding):
    return {"rule": finding} if finding is not None else None


def measured(values, *, budget=None):
    rows = Reads(row_for(finding) for finding in values)
    report = dict(version=1, scope="repository", providers=[], findings=rows)
    result = retrieve_from_scan(KNOWLEDGE, report, [], 3, lesson_bytes=budget)
    return dict(tags=result["tags"], selected=[row["id"] for row in result["lessons"]], visited=rows.inspected)


def independently_collect(values):
    selected, informative = set(), 0
    visited = 0
    for visited, name in enumerate(values[:64], 1):
        keys = TOPICS.get(name, set())
        if not keys <= selected:
            selected |= keys
            informative += 1
            if informative == 8:
                break
    lessons = [key for key, tags in LESSONS.items() if tags[0] in selected]
    return dict(tags=sorted(selected), selected=lessons, visited=visited)


def generated(count):
    rng = Random(6181171)
    names = tuple(TOPICS)
    targets, observed = [], []
    for _ in range(count):
        repeated = [rng.choice(names)] * rng.randrange(0, 75)
        later = [rng.choice(names) for _ in range(rng.randrange(2, 12))]
        inputs = repeated + later
        targets.append(independently_collect(inputs))
        observed.append(measured(inputs))
    return dict(cases=count, matched=sum(left == right for left, right in zip(targets, observed)),
                selected_match=sum(left["selected"] == right["selected"] for left, right in zip(targets, observed)),
                max_visited=max(row["visited"] for row in observed),
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    rows = {name: measured(fixture(name)) for name in contract["expected"]}
    rows["exact-cap"] = measured(fixture("repeat"), budget=2)
    rows["seeded"] = generated(contract["trials"])
    return rows


def compare(rows, baseline, contract):
    if not all(rows[name] == dict(tags=wanted[0], selected=wanted[1], visited=wanted[2])
               for name, wanted in contract["expected"].items()):
        return False
    after, old = rows["seeded"], baseline["seeded"]
    return (
        rows["exact-cap"] == dict(rows["repeat"], selected=[])
        and rows["common-prefix"] == baseline["common-prefix"]
        and rows["empty"] == baseline["empty"]
        and baseline["repeat"]["selected"] == ["bb-cache"]
        and after["cases"] == after["matched"] == contract["trials"] == old["cases"]
        and after["targets"] == old["targets"] and after["max_visited"] == 64 and old["max_visited"] == 8
        and after["selected_match"] - old["selected_match"] >= contract["minimum_new"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
