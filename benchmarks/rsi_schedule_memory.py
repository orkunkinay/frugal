"""Check that saved schedule evidence selects bounded, relevant lessons."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts.rsi import retrieve_from_scan

SUITE = "schedule-memory"
PROTOCOL = "rsi/schedule-memory-protocol-v1.json"
HARNESS = "benchmarks/rsi_schedule_memory.py"
KNOWLEDGE = dict(version=1, entries={
    "a-general-vercel": dict(tags=["vercel"], status="validated", lesson="Confirm the project and environment."),
    "beta-schedules": dict(tags=["vercel", "scheduling", "vercel-schedules"], status="validated",
                           lesson="Treat the SDK and static beta targets as distinct observations."),
    "legacy-cron": dict(tags=["vercel", "scheduling", "legacy-cron"], status="validated",
                        lesson="Compare configured paths with local handlers before inferring work."),
    "rejected-schedule-observation": dict(tags=["vercel", "scheduling", "legacy-cron"], status="rejected",
                                         lesson="A declaration alone provided no observed count."),
})


def evaluate(name):
    report = dict(version=1, scope="repository", providers={"vercel": []}, findings=[])
    limit, statuses = 1, ()
    if name.endswith("-trace") or name == "malformed":
        report = dict(version=1, scope="static-imports", services={"vercel": {}}, findings=[])
        if name == "legacy-trace":
            report["scheduled_by"] = ["project/vercel.json"]
        elif name == "beta-trace":
            report["vercel_scheduled_by"] = ["vercel.json"]
        else:
            report.update(scheduled_by="vercel.json", vercel_scheduled_by=["UNKNOWN_SECRET"])
    if name in {"unresolved", "mixed", "rejected"}:
        report["cron_jobs"] = [{"config": "vercel.json", "declared": 1, "linked": 0, "unresolved": 1}]
    if name == "mixed":
        report["vercel_schedules"] = [{"config": "vercel.json", "declared": 2, "linked": 1, "queues": 1}]
        limit = 2
    if name == "sdk":
        report["providers"]["vercel"] = [{"kind": "schedule-sdk", "path": "scheduler.ts"}]
    if name == "bad-repository-count":
        report["vercel_schedules"] = [{"declared": True}, {"declared": None}]
    if name == "arbitrary-text":
        report["findings"] = [{"rule": "invented", "evidence": "cron LEGACY_SECRET beta schedule"}]
    if name == "rejected":
        statuses = ("rejected",)
    result = retrieve_from_scan(KNOWLEDGE, report, [], limit, statuses=statuses)
    rendered = as_json(result).encode()
    return dict(tags=result["tags"], ids=[lesson["id"] for lesson in result["lessons"]],
                bytes=len(rendered), digest=hashlib.sha256(rendered).hexdigest(),
                disclosed=b"SECRET" in rendered)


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
    rows = {name: evaluate(name) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["ids"] == contract["ids"][name] and row["disclosed"] is False
                     and row["bytes"] <= contract["max_bytes"]
                     and (row["digest"] == prior[name]["digest"] if name in contract["unchanged"]
                          else row["tags"] == contract["tags"][name])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
