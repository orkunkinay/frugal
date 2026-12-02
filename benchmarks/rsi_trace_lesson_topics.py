"""Check scoped lesson eligibility independently of scheduling and provider ties."""

from copy import deepcopy
from hashlib import sha256
from inspect import signature
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_route_memory import KNOWLEDGE, PRIVATE, case, synthetic_mix, trace
from engine.data import as_json
from scripts import rsi

SUITE = "trace-specific-lesson-eligibility"
PROTOCOL = "rsi/trace-lesson-topics-protocol-v1.json"
HARNESS = "benchmarks/rsi_trace_lesson_topics.py"
INPUTS = ("benchmarks/rsi_route_memory.py", "benchmarks/rsi_batch_trace.py")


def measure(contract):
    knowledge = deepcopy(KNOWLEDGE)
    for key, topics in {"beta-trigger": ["vercel-schedules"], "legacy-trigger": ["legacy-cron"],
                        "database-projection": ["supabase"], "stale-cache": ["caching", "freshness"]}.items():
        knowledge["entries"][key]["requires_trace_topics"] = topics
    knowledge["entries"]["beta-rejected"] = dict(status="rejected", tags=["vercel", "vercel-schedules"],
                                                 requires_trace_topics=["vercel-schedules"], lesson="Fixture failure.")
    actual, _, _, _ = case("actual-scheduled", Random(1))
    routes = actual["traces"]
    legacy = routes["app/api/route-0/route.ts"]
    beta = routes["api/private.ts"]
    plain = routes["app/api/route-1/route.ts"]
    path = "app/api/shared/route.ts"
    malformed = trace(path, "vercel", "unknown")
    malformed.update(scheduled_by="vercel.json", vercel_scheduled_by=[PRIVATE])
    supabase = next(iter(synthetic_mix(["projection"])["traces"].values()))
    postgres = next(iter(synthetic_mix(["database"])["traces"].values()))
    reported = dict(version=1, scope="repository", providers={"vercel": []}, findings=[])
    cache = next(iter(synthetic_mix(["cache"])["traces"].values()))
    unknown = next(iter(synthetic_mix(["unknown"])["traces"].values()))
    available = "trace_scoped" in signature(rsi.retrieve).parameters
    cases = {
        "actual-legacy": (legacy, [], (), False, 1),
        "actual-beta": (beta, [], (), False, 1),
        "actual-plain": (plain, [], (), False, 1),
        "actual-batch": (actual, [], (), True, 3),
        "explicit-provider": (legacy, ["vercel"], (), False, 2),
        "explicit-exact": (plain, ["vercel-schedules"], (), False, 1),
        "malformed-signal": (malformed, [], (), False, 2),
        "reject-beta": (beta, [], ("rejected",), False, 1),
        "reject-plain": (plain, [], ("rejected",), False, 1),
        "confirmed-supabase": (supabase, [], (), False, 1),
        "ordinary-postgres": (postgres, [], (), False, 2),
        "any-prerequisite": (dict(cache, findings=[{"rule": "cache-bypass"}]), [], ("rejected",), False, 1),
        "unknown": (unknown, [], (), False, 1),
        "broad": (reported, [], (), False, 3),
        "broad-batch": (actual, [], (), False, 3),
        "manual": (None, ["vercel"], (), False, 2),
        "invalid-annotation": (plain, [], (), False, 1),
    }
    rows = {}
    for name in contract["scenarios"]:
        report, tags, statuses, per_trace, limit = cases[name]
        data = knowledge
        if name == "invalid-annotation":
            data = deepcopy(knowledge)
            data["entries"]["beta-trigger"]["requires_trace_topics"] = PRIVATE
        try:
            if report is None:
                result = {"tags": tags, "lessons": rsi.retrieve(data, tags, limit, statuses=statuses)}
            else:
                result = rsi.retrieve_from_scan(data, report, tags, limit, statuses=statuses, per_trace=per_trace)
        except ValueError as error:
            rows[name] = dict(available=available, error=str(error), private=PRIVATE not in str(error))
        else:
            rendered = as_json(result).encode()
            # The invalid trusted memory object is a benchmark input, never persisted.
            public = b"REPOSITORY_PAYLOAD_FIXTURE" not in rendered if name != "invalid-annotation" else None
            rows[name] = dict(available=available, error=None, private=public,
                              targets=[item["id"] for item in result["lessons"]], tags=result["tags"],
                              assignments=result.get("trace_lessons"), digest=sha256(rendered).hexdigest())
    return rows


def compare(rows, baseline, contract):
    return all(row["available"] is True and not baseline[key]["available"] and row["private"] is True
               and row["error"] == contract["errors"].get(key)
               and (key in contract["errors"] or (row["targets"] == contract["targets"][key]
                    and row["tags"] == baseline[key]["tags"]
                    and row["assignments"] == contract["assignments"].get(key)
                    and (key not in contract["unchanged"] or row["digest"] == baseline[key]["digest"])))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
