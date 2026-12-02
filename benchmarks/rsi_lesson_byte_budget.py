"""Check exact serialized lesson budgets and preserve relevant short alternatives."""

from hashlib import sha256
from inspect import signature
import json
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from scripts import rsi

SUITE = "bounded-serialized-lesson-context"
PROTOCOL = "rsi/lesson-byte-budget-protocol-v1.json"
HARNESS = "benchmarks/rsi_lesson_byte_budget.py"


def entry(topic, sentence):
    return dict(tags=[topic], lesson=sentence, status="validated")


def local_catalog():
    return dict(version=1, entries={
        "a-large": entry("common", "Large context. " * 150),
        "b-short": entry("common", "Compact result."),
        "c-next": entry("common", "Second choice."),
        "a-r2-detailed": entry("r2", "Extensive read. " * 100),
        "b-r2-compact": entry("r2", "Check storage class."),
        "c-logs": entry("observability", "Compare uncompressed bytes."),
        "d-worker": entry("cloudflare", "Read the invoice."),
        "unicode": entry("unicode", "Accented café, an emoji 🧮, and a quote \"."),
    })


def selected(catalog, *keys):
    return [dict(id=key, **catalog["entries"][key]) for key in keys]


def encoded(items):
    return json.dumps(items, indent=2, sort_keys=True, ensure_ascii=True).encode("ascii")


def traced():
    services = {"objects": ["cloudflare", "cloudflare-r2"], "logs": ["cloudflare", "cloudflare-observability"],
                "worker": ["cloudflare"]}
    return dict(version=1, scope="static-imports-batch", traces={
        key: dict(version=1, scope="static-imports", entrypoint=key, services=value, findings=[])
        for key, value in services.items()
    })


def observe(name, enabled):
    catalog = local_catalog()
    limit, tags, budget = 2, ["common"], None
    if name in {"skip-large", "too-small-for-two"}:
        budget = len(encoded(selected(catalog, "b-short", "c-next"))) - (name == "too-small-for-two")
    elif name == "empty-budget":
        budget = 2
    elif name == "invalid":
        budget = True
    elif name in {"unicode-exact", "unicode-short"}:
        tags = ["unicode"]
        budget = len(encoded(selected(catalog, "unicode"))) - (name == "unicode-short")
    elif name == "batch":
        budget = len(encoded(selected(catalog, "b-r2-compact", "c-logs")))
    elif name == "guided":
        budget = len(encoded(selected(catalog, "c-logs")))
    options = {"lesson_bytes": budget} if enabled and budget is not None else {}
    count = []

    def counted(value):
        count.append(1)
        return rsi_as_json(value)

    rsi_as_json = rsi.as_json
    try:
        with patch.object(rsi, "as_json", side_effect=counted):
            if name == "batch":
                report = rsi.retrieve_from_scan(catalog, traced(), (), 3, per_trace=True, **options)
            elif name == "guided":
                report = rsi.retrieve_from_scan(catalog, traced()["traces"]["logs"], (), 2, **options)
            else:
                report = dict(lessons=rsi.retrieve(catalog, tags, limit, **options))
    except ValueError as error:
        return {"error": str(error)}
    data = encoded(report["lessons"])
    return dict(ids=[item["id"] for item in report["lessons"]], bytes=len(data), budget=budget,
                routes=report.get("trace_lessons"), serializations=len(count), digest=sha256(data).hexdigest())


def generated(trials, enabled):
    rng = Random(19374)
    exact = bounded = fewer = 0
    targets = []
    for _ in range(trials):
        keys = [f"lesson-{index:02}" for index in range(rng.randrange(1, 17))]
        catalog = dict(version=1, entries={
            key: entry("common", rng.choice(("word ", "漢字", "🌱")) * rng.randrange(1, 110)) for key in keys
        })
        budget, cap = rng.randrange(2, 900), rng.randrange(1, 7)
        expected = []
        for row in selected(catalog, *keys):
            if len(encoded([*expected, row])) <= budget:
                expected.append(row)
            if len(expected) == cap:
                break
        reference = encoded(expected)
        targets.append(sha256(reference).hexdigest())
        options = {"lesson_bytes": budget} if enabled else {}
        current = encoded(rsi.retrieve(catalog, ["common"], cap, **options))
        exact += current == reference
        bounded += len(current) <= budget
        fewer += len(current) < len(encoded(selected(catalog, *keys[:cap])))
    return dict(cases=trials, exact=exact, bounded=bounded, fewer=fewer,
                targets=sha256(encoded(targets)).hexdigest())


def measure(contract):
    supported = "lesson_bytes" in signature(rsi.retrieve).parameters
    rows = {name: observe(name, supported) for name in contract["expected"]}
    rows["seeded"] = generated(contract["trials"], supported)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row = rows[name]
        if isinstance(expected, str):
            if row.get("error") != expected:
                return False
        elif [row["ids"], row["routes"]] != expected:
            return False
        elif row["budget"] is not None and row["bytes"] > row["budget"]:
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (rows["ordinary"] == baseline["ordinary"] and rows["ordinary"]["serializations"] == 0
            and rows["unicode-exact"]["bytes"] == rows["unicode-exact"]["budget"]
            and row["cases"] == row["exact"] == row["bounded"] == contract["trials"]
            and row["targets"] == old["targets"] and row["fewer"] >= contract["minimum_fewer"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
