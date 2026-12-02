"""Test whether saved evidence selects only applicable cloud product lessons."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine.discovery import scan
from scripts.rsi import retrieve, retrieve_from_scan

SUITE = "guided-metered-product-lesson-scope"
PROTOCOL = "rsi/metered-lesson-scope-protocol-v1.json"
HARNESS = "benchmarks/rsi_metered_lesson_scope.py"


def item(tags, *, scope=None, status="validated", length=1):
    lesson = dict(tags=tags, status=status, lesson="local fixture " * length)
    if scope is not None:
        lesson["requires_evidence_topics"] = scope
    return lesson


def knowledge():
    return dict(version=1, entries={
        "a-r2": item(["cloudflare", "storage", "r2"], scope=["r2"], length=52),
        "a-supabase-drain": item(["supabase", "database", "supabase-log-drain"],
                                 scope=["supabase-log-drain"], length=48),
        "b-observability": item(["cloudflare", "observability"], scope=["observability"], length=22),
        "c-generic-worker": item(["cloudflare"]),
        "d-queue": item(["cloudflare", "queues"], scope=["queues"], length=14),
        "r2-rejected": item(["cloudflare", "r2"], scope=["r2"], status="rejected"),
        "v-cron": dict(item(["vercel", "legacy-cron"]), requires_trace_topics=["legacy-cron"]),
        "z-database": item(["supabase", "database"]),
    })


def static(*services):
    return dict(version=1, scope="repository", providers=list(services), findings=[])


def configuration(name):
    content = '{"name":"worker"}'
    if name == "r2-config":
        content = '{"name":"worker","r2_buckets":[{"binding":"OBJECTS"}]}'
    elif name == "obs-brief":
        content = '{"name":"worker","observability":{"logs":{"persist":false}}}'
    with TemporaryDirectory() as directory:
        root = Path(directory)
        (root / "wrangler.json").write_text(content, encoding="utf-8")
        return scan(root, brief=1 if name == "obs-brief" else None)


def trace(name, *services):
    return dict(version=1, scope="static-imports", entrypoint=name, services=list(services), findings=[])


def select(name):
    catalog = knowledge()
    limit, tags, statuses, per_trace = 1, [], (), False
    if name in {"plain-worker", "r2-config", "obs-brief", "manual-override"}:
        report = configuration(name)
    elif name == "batch":
        report = dict(version=1, scope="static-imports-batch", traces={
            "assets": trace("assets", "cloudflare", "cloudflare-r2"),
            "logs": trace("logs", "cloudflare", "cloudflare-observability"),
            "worker": trace("worker", "cloudflare"),
        })
        limit, per_trace = 3, True
    elif name in {"supabase", "manual-drain"}:
        report = static("supabase")
    elif name == "queue-signal":
        report = static("cloudflare", "cloudflare-queues")
    elif name == "unknown-product":
        report = static("cloudflare", "cloudflare-r2-fake")
    elif name == "legacy-trace":
        report = dict(trace("cron", "vercel"), scheduled_by=["vercel.json"])
    elif name == "invalid-prerequisite":
        report = static("cloudflare")
        catalog["entries"]["a-r2"]["requires_evidence_topics"] = "r2"
    else:
        report = static("cloudflare", "cloudflare-r2")
        statuses = ("rejected",)
    if name == "direct-manual":
        lessons = retrieve(catalog, ["cloudflare"], 1)
        result = dict(lessons=lessons, tags=["cloudflare"])
    else:
        if name == "manual-override":
            tags = ["observability"]
        elif name == "manual-drain":
            tags = ["supabase-log-drain"]
        try:
            result = retrieve_from_scan(catalog, report, tags, limit, statuses=statuses, per_trace=per_trace)
        except ValueError as error:
            return {"error": str(error)}
    return dict(ids=[item["id"] for item in result["lessons"]], topics=result["tags"],
                trace=result.get("trace_lessons"), bytes=len(as_json(result).encode()))


def measure(contract):
    return {name: select(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row = rows[name]
        if "error" in expected:
            if row != expected or "error" in baseline[name]:
                return False
        elif [row["ids"], row["topics"], row["trace"]] != expected:
            return False
    return (all(rows[name] == baseline[name] for name in contract["unchanged"])
            and all(rows[name]["bytes"] * 2 < baseline[name]["bytes"] for name in contract["less_context"])
            and all(rows[name]["ids"] != baseline[name]["ids"] for name in contract["better"]))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
