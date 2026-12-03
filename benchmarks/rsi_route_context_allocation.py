"""Evaluate route coverage under a shared serialized lesson budget."""

from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from scripts import rsi

SUITE = "route-lesson-coverage-packing"
PROTOCOL = "rsi/route-context-allocation-protocol-v1.json"
HARNESS = "benchmarks/rsi_route_context_allocation.py"
PRIVATE = "UNTRUSTED_PRIVATE_TEXT"


def encode(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, indent=2).encode("ascii")


def fixture(support, lengths, language):
    knowledge, winners, traces = dict(version=1, entries={}), {}, {}
    for index, (count, length) in enumerate(zip(support, lengths, strict=True)):
        topic, key = f"topic-{index:02}", f"lesson-{index:02}"
        knowledge["entries"][key] = dict(status="validated", tags=[topic], lesson=language * length)
        for _ in range(count):
            route = f"routes/{len(traces):02}.js"
            traces[route] = ({topic}, set())
            winners[route] = key
    return knowledge, winners, traces


def encoded_selection(knowledge, keys):
    return encode([dict(id=key, **knowledge["entries"][key]) for key in keys])


def independent(knowledge, winners, limit, budget):
    counts = Counter(winners.values())
    ordered = sorted(counts, key=lambda key: (-counts[key], key))
    available = [key for key in ordered if budget is None or len(encoded_selection(knowledge, [key])) <= budget]
    greedy = []
    for key in available:
        choice = [*greedy, key]
        if budget is None or len(encoded_selection(knowledge, choice)) <= budget:
            greedy = choice
        if len(greedy) == limit:
            break
    if budget is None:
        return greedy, greedy
    weights = [len(encoded_selection(knowledge, [key])) - 2 for key in available]
    opt = min(
        (-sum(counts[available[index]] for index in group), sum(weights[index] for index in group), group)
        for count in range(min(limit, len(available)) + 1)
        for group in combinations(range(len(available)), count)
        if 2 + sum(weights[index] for index in group) <= budget
    )
    return (greedy if sum(counts[key] for key in greedy) == -opt[0] else [available[index] for index in opt[2]], greedy)


def observe(knowledge, winners, traces, limit, budget):
    expected, greedy = independent(knowledge, winners, limit, budget)
    with patch.object(rsi, "as_json", wraps=rsi.as_json) as calls:
        result = rsi.retrieve_trace_bundle(knowledge, traces, (), limit, (), set(), budget)
    ids = [lesson["id"] for lesson in result["lessons"]]
    data = encode(result["lessons"])
    mapped = {route: winner if winner in ids else None for route, winner in winners.items()}
    return dict(expected=expected, greedy=greedy, selected=ids, covered=sum(val is not None for val in mapped.values()),
                needed=sum(winner in expected for winner in winners.values()), bytes=len(data), budget=budget,
                matches=(result["trace_lessons"] == mapped and data == encoded_selection(knowledge, ids)),
                serializations=calls.call_count, digest=sha256(encode(result)).hexdigest())


def named(name):
    shape = {
        "three-versus-four": ([3, 2, 2], [190, 5, 5], 2, "word", [1, 2]),
        "single-big": ([5, 2, 2], [190, 5, 5], 2, "word", [0]),
        "one-byte-short": ([3, 2, 2], [190, 5, 5], 2, "word", [1, 2]),
        "three-small": ([4, 2, 2, 2], [400, 3, 3, 3], 3, "x", [1, 2, 3]),
        "unicode": ([3, 2, 2], [130, 3, 3], 2, "é🥬", [1, 2]),
        "maximum-width": ([1] * 16, list(range(16, 0, -1)), 10, "-a", list(range(8, 16))),
        "uncapped": ([3, 2, 2], [150, 5, 5], 2, "x", []),
        "limit-one": ([3, 2, 2], [150, 5, 5], 1, "x", [0, 1]),
        "all-too-large": ([3, 2, 2], [150, 50, 50], 2, "x", []),
    }
    support, lengths, limit, language, allowed = shape[name]
    knowledge, winners, traces = fixture(support, lengths, language)
    budget = len(encoded_selection(knowledge, [f"lesson-{index:02}" for index in allowed]))
    if name == "uncapped":
        budget = None
    if name == "one-byte-short":
        budget -= 1
    if name in {"three-versus-four", "unicode", "three-small"}:
        heavy = len(encoded_selection(knowledge, ["lesson-00"]))
        budget = max(budget, heavy)
    return observe(knowledge, winners, traces, limit, budget)


def generated(trials):
    rng = Random(94182)
    totals = Counter()
    answers = []
    for _ in range(trials):
        names = rng.randrange(2, 10)
        support = [1] * names
        for _ in range(rng.randrange(17 - names)):
            support[rng.randrange(names)] += 1
        lengths = [rng.randrange(2, 75) for _ in support]
        knowledge, winners, traces = fixture(support, lengths, rng.choice(("a", "é", "🍀")))
        limit, budget = rng.randrange(1, min(10, names) + 1), rng.randrange(2, 800)
        result = observe(knowledge, winners, traces, limit, budget)
        answers.append(result["expected"])
        totals.update(matched=result["expected"] == result["selected"], fits=result["bytes"] <= budget,
                      mapped=result["matches"], covered=result["covered"], optimum=result["needed"])
    return dict(totals, cases=trials, oracle=sha256(encode(answers)).hexdigest())


def public_example():
    knowledge = dict(version=1, entries={
        "r2-long": dict(tags=["r2"], status="validated", lesson="x" * 120),
        "log-short": dict(tags=["observability"], status="validated", lesson="log."),
        "queue-short": dict(tags=["queues"], status="validated", lesson="queue."),
    })
    report = dict(version=1, scope="static-imports-batch", traces={})
    for product, count in (("r2", 3), ("observability", 2), ("queues", 2)):
        for index in range(count):
            path = f"{product}/{index}.js"
            report["traces"][path] = dict(version=1, scope="static-imports", entrypoint=path,
                                          services=["cloudflare-" + product], findings=[dict(source=PRIVATE)])
    budget = max(len(encoded_selection(knowledge, keys)) for keys in (["r2-long"], ["log-short", "queue-short"]))
    result = rsi.retrieve_from_scan(knowledge, report, (), 2, per_trace=True, lesson_bytes=budget)
    return dict(selected=[row["id"] for row in result["lessons"]],
                covered=sum(value is not None for value in result["trace_lessons"].values()),
                private=PRIVATE not in encode(result).decode("ascii"), fits=len(encode(result["lessons"])) <= budget)


def measure(contract):
    rows = {}
    for case in contract["scenarios"]:
        if case == "seeded":
            rows[case] = generated(contract["trials"])
        elif case == "public":
            rows[case] = public_example()
        else:
            rows[case] = named(case)
    return rows


def compare(rows, baseline, contract):
    test, old = rows["seeded"], baseline["seeded"]
    if (test["oracle"] != old["oracle"] or test["cases"] != test["fits"] or test["cases"] != test["mapped"]
            or test["cases"] != test["matched"] or test["cases"] != contract["trials"]
            or test["covered"] != test["optimum"] or test["covered"] - old["covered"] < contract["minimum_extra_routes"]):
        return False
    if rows["uncapped"] != baseline["uncapped"] or rows["uncapped"]["serializations"] != 0:
        return False
    if (rows["public"] != {"selected": ["log-short", "queue-short"], "covered": 4, "private": True, "fits": True}
            or baseline["public"]["covered"] != 3):
        return False
    for name in contract["scenarios"]:
        if name in {"public", "seeded"}:
            continue
        row, before = rows[name], baseline[name]
        if not row["matches"] or row["selected"] != row["expected"] or row["expected"] != before["expected"]:
            return False
        if row["budget"] is not None and row["bytes"] > row["budget"]:
            return False
        if row["covered"] != row["needed"] or row["covered"] < before["covered"]:
            return False
    return all(rows[name]["covered"] == expected and baseline[name]["covered"] < expected
               for name, expected in contract["extra_routes"].items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
