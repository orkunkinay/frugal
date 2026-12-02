"""Compare one bounded route lesson bundle with individual trace retrieval."""

from collections import Counter
from hashlib import sha256
from inspect import signature
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_batch_trace import fixture as route_fixture
from engine.data import as_json
from engine.discovery import scan
from engine.trace import trace_many
from scripts import rsi

SUITE = "route-balanced-lesson-retrieval"
PROTOCOL = "rsi/route-memory-protocol-v1.json"
HARNESS = "benchmarks/rsi_route_memory.py"
INPUTS = ("benchmarks/rsi_batch_trace.py",)
PRIVATE = "REPOSITORY_PAYLOAD_FIXTURE"
LESSONS = {
    "database-scan": ("validated", ["analysis", "database", "measurement"],
                      "Compare matched query outputs and observe database scan work before changing query semantics."),
    "database-projection": ("validated", ["bandwidth", "database", "supabase"],
                            "Use the row fields the application consumes, then measure bytes for the same permission and row mix."),
    "host-configuration": ("validated", ["vercel"], "Confirm the affected project and the allocation of its hosting meters."),
    "legacy-trigger": ("validated", ["legacy-cron", "scheduling", "vercel"],
                       "Confirm which configured path runs, then compare schedule cadence with measured request times."),
    "beta-trigger": ("conditional", ["scheduling", "vercel", "vercel-schedules"],
                     "Verify that a referenced queue handler and its trigger are active in the reviewed environment."),
    "model-input": ("validated", ["ai"], "Measure charged input and output classes separately and compare the delivered response."),
    "storage-touch-cost": ("validated", ["bandwidth", "storage"],
                           "Count object operations and bytes in the same billing scope before adding another copy."),
    "stale-cache": ("rejected", ["caching", "freshness"], "A stale response failed the fixture's original freshness assertion."),
}
KNOWLEDGE = dict(version=1, entries={key: dict(
    status=status, tags=tags, lesson=lesson,
    conditions="Use the same workload, permissions, deployment and resource scope throughout a matched comparison.",
    evidence=f"rsi/evidence/{key}.json",
) for key, (status, tags, lesson) in LESSONS.items()})


def batch(traces):
    return dict(version=1, scope="static-imports-batch", traces=traces)


def trace(path, provider, rule):
    return dict(version=1, scope="static-imports", entrypoint=path, services={provider: {"path": PRIVATE}},
                findings=[dict(rule=rule, source=PRIVATE)], metadata=PRIVATE)


def synthetic_mix(choices):
    units = {}
    for index, name in enumerate(choices):
        path = f"functions/fixture-{index:02}.ts"
        provider, rule = {
            "database": ("postgres", "loop-query"), "projection": ("supabase", "wildcard-select"),
            "storage": ("object-storage", "image-transform"), "ai": ("ai-api", "provider-call"),
            "cache": ("unknown", "cache-bypass"), "unknown": ("unknown", "unknown"),
        }[name]
        units[path] = trace(path, provider, rule)
    return batch(units)


def case(name, random):
    limit, tags, statuses = 3, [], ()
    if name in {"actual-mixed", "actual-scheduled"}:
        with TemporaryDirectory() as directory:
            root = Path(directory)
            routes, _ = route_fixture(name.removeprefix("actual-"), root)
            return batch(trace_many(scan(root), routes)), limit, tags, statuses
    if name == "shared":
        report = synthetic_mix(["database"] * 16)
    elif name == "sparse":
        report = synthetic_mix(["database", "storage", "ai"])
    elif name == "unknown":
        report = synthetic_mix(["unknown", "database"])
    elif name == "filtered":
        report = synthetic_mix(["database", "cache", "cache", "storage"])
        statuses = ("rejected",)
    elif name == "explicit":
        report = synthetic_mix(["projection", "database", "storage", "ai"])
        tags = ["ai"]
    elif name == "cap":
        report = synthetic_mix(["ai", "storage", "database", "database", "database", "storage"])
        limit = 2
    elif name == "invalid":
        report = synthetic_mix(["database", "storage"])
        next(iter(report["traces"].values()))["entrypoint"] = "different.ts"
    elif name == "single":
        report = next(iter(synthetic_mix(["database"])["traces"].values()))
    elif name == "seeded":
        names = ["database", "projection", "storage", "ai", "cache", "unknown"]
        report = synthetic_mix(random.choices(names, k=random.randint(2, 16)))
        limit = random.randint(1, 6)
    else:
        raise ValueError("unknown benchmark case")
    return report, limit, tags, statuses


def observe(name, random, available):
    report, limit, tags, statuses = case(name, random)
    def invoke(data, count, **options):
        try:
            return rsi.retrieve_from_scan(KNOWLEDGE, data, tags, count, statuses=statuses, **options), None
        except ValueError as error:
            return None, str(error)

    ordinary, ordinary_error = invoke(report, limit)
    routes = report.get("traces", {})
    old = {path: invoke(data, 1)[0] for path, data in routes.items()} if ordinary_error is None else {}
    winners = {path: next((lesson["id"] for lesson in advice["lessons"]), None) for path, advice in old.items()}
    support = Counter(lesson for lesson in winners.values() if lesson is not None)
    selected = sorted(support, key=lambda key: (-support[key], key))[:limit]
    expected = {path: lesson if lesson in selected else None for path, lesson in winners.items()}
    grouped, error, matching, calls = None, None, False, 0
    if available:
        with patch.object(rsi, "retrieve", wraps=rsi.retrieve) as retrieve:
            grouped, error = invoke(report, limit, per_trace=True)
            calls = retrieve.call_count
        if grouped is not None:
            lessons = grouped["lessons"]
            direct = {item["id"]: item for advice in old.values() for item in advice["lessons"]}
            matching = (grouped["trace_lessons"] == expected and [lesson["id"] for lesson in lessons] == selected
                        and all(lesson == direct[lesson["id"]] for lesson in lessons)
                        and grouped["tags"] == ordinary["tags"])
    return dict(available=available, ordinary=sha256(as_json(ordinary).encode()).hexdigest(), ordinary_error=ordinary_error,
                expected=selected, actual=[item["id"] for item in grouped["lessons"]] if grouped else None,
                matches=matching, error=error, private=PRIVATE not in as_json(grouped), calls=calls, individual_calls=len(old),
                eligible=sum(lesson is not None for lesson in winners.values()),
                covered=sum(value is not None for value in expected.values()),
                bytes=[sum(len(as_json(advice).encode()) for advice in old.values()),
                       len(as_json(grouped).encode()) if grouped else None])


def measure(contract):
    available = "per_trace" in signature(rsi.retrieve_from_scan).parameters
    random = Random(209)
    return {name: [observe(name, random, available) for _ in range(contract["seeded_trials"] if name == "seeded" else 1)]
            for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(len(tests) == len(baseline[name]) == (contract["seeded_trials"] if name == "seeded" else 1) and all(
        row["available"] is True and old["available"] is False and row["private"] is True
        and all(row[key] == old[key] for key in ("ordinary", "ordinary_error", "expected", "eligible", "covered", "individual_calls"))
        and (row["error"] == contract["errors"][name] if name in contract["errors"] else
             row["error"] is None and row["matches"] is True and row["actual"] == row["expected"]
             and row["calls"] <= row["individual_calls"]
             and (name not in contract["max_byte_percent"]
                  or 100 * row["bytes"][1] <= contract["max_byte_percent"][name] * row["bytes"][0])
             and (name not in contract["expected_ids"] or row["actual"] == contract["expected_ids"][name]))
        for row, old in zip(tests, baseline[name], strict=True)) for name, tests in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
