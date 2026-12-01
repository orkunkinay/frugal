"""Compare per-route lesson lookup with one bounded batch result."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts import rsi

SUITE = "batch-trace-guidance"
PROTOCOL = "rsi/batch-guidance-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_guidance.py"
KNOWLEDGE = dict(version=1, entries={
    "legacy-cron": dict(tags=["vercel", "scheduling", "legacy-cron"], status="validated",
                        lesson="Confirm the declaration's scope and the handler before budgeting the job."),
    "private-schedule": dict(tags=["vercel", "scheduling", "vercel-schedules"], status="validated",
                             lesson="Check the build identifier and the sole private trigger."),
    "unverified-runtime": dict(tags=["vercel", "scheduling", "legacy-cron"], status="rejected",
                                lesson="The declaration supplied no observed schedule count."),
    "supabase-egress": dict(tags=["database", "supabase"], status="validated", lesson="Measure uncached egress."),
    "ai-consumption": dict(tags=["ai"], status="validated", lesson="Bound attempts and output tokens."),
    "worker-analytics": dict(tags=["cloudflare"], status="validated", lesson="Keep estimates separate from billing."),
})


def fixture(name):
    def route(path, provider, field=None):
        report = dict(version=1, scope="static-imports", entrypoint=path,
                      services={provider: {}}, findings=[])
        if field:
            report[field] = ["vercel.json"]
        return report

    options, outcomes, limit = [], (), 1
    if name == "mixed":
        routes = {f"{provider}.ts": route(f"{provider}.ts", provider)
                  for provider in ("supabase", "ai-api", "cloudflare")}
        limit = 3
    elif name == "schedules":
        routes = {"cron.ts": route("cron.ts", "vercel", "scheduled_by"),
                  "private.ts": route("private.ts", "vercel", "vercel_scheduled_by")}
        options, limit = ["scheduling"], 2
    else:
        routes = {f"route-{i}.ts": route(f"route-{i}.ts", "vercel", "scheduled_by") for i in range(4)}
        options = ["scheduling"]
    if name == "rejected":
        outcomes = ("rejected",)
    if name == "empty":
        routes.clear()
    if name == "wrong-route":
        routes["route-0.ts"]["entrypoint"] = "PRIVATE_FIXTURE.ts"
    if name == "wrong-scope":
        routes["route-0.ts"]["scope"] = "repository"
    if name == "too-many":
        routes = {f"route-{i}.ts": route(f"route-{i}.ts", "vercel", "scheduled_by") for i in range(17)}
    if name == "single":
        return routes, next(iter(routes.values())), options, outcomes, limit
    return routes, dict(version=1, scope="static-imports-batch", traces=routes), options, outcomes, limit


def evaluate(name, baseline):
    routes, report, topics, outcomes, limit = fixture(name)
    batches = tuple(routes.values()) if baseline and name != "single" else (report,)
    with patch("scripts.rsi.retrieve", wraps=rsi.retrieve) as calls:
        try:
            rows = [rsi.retrieve_from_scan(KNOWLEDGE, item, topics, limit if len(batches) == 1 else 1,
                                           statuses=outcomes) for item in batches]
        except ValueError:
            return dict(ids=None, tags=None, bytes=0, calls=calls.call_count, digest=None, safe=True)
    payload = as_json(rows).encode()
    return dict(ids=[row["id"] for group in rows for row in group["lessons"]],
                tags=sorted({tag for group in rows for tag in group["tags"]}), bytes=len(payload),
                calls=calls.call_count, digest=hashlib.sha256(payload).hexdigest(),
                safe=b"PRIVATE_FIXTURE" not in payload)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    rows = {name: evaluate(name, args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["safe"] is True and row["ids"] == contract["ids"].get(name)
                     and row["calls"] == (0 if name in contract["invalid"] else 1)
                     and (name in contract["invalid"] or row["tags"] == prior[name]["tags"])
                     and (name not in contract["smaller"] or 2 * row["bytes"] <= prior[name]["bytes"])
                     and (name != "single" or row["digest"] == prior[name]["digest"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
