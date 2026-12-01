"""Compare broad, explicitly focused and route-specific memory selection."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.discovery import scan
from scripts.rsi import retrieve_from_scan

SUITE = "specific-memory-priority"
PROTOCOL = "rsi/memory-priority-protocol-v1.json"
HARNESS = "benchmarks/rsi_topic_priority.py"


def evaluate(name, broad, knowledge):
    report, tags, outcomes = broad, [], ()
    if name == "broad-focused":
        tags = ["scheduling"]
    if name in {"legacy-trace", "beta-trace", "manual-trace", "rejected-trace"}:
        report = dict(version=1, scope="static-imports", services={key: {} for key in broad["providers"]},
                      findings=broad["findings"][:8])
        field = "vercel_scheduled_by" if name == "beta-trace" else "scheduled_by"
        report[field] = ["vercel.json"]
    if name == "manual-trace":
        tags = ["caching"]
    if name == "rejected-trace":
        outcomes = ("rejected",)
    if name == "ordinary-diff":
        report = dict(version=1, scope="changed-files", providers={}, findings=[{"rule": "loop-query"}])
    selected = retrieve_from_scan(knowledge, report, tags, limit=1, statuses=outcomes)
    raw = as_json(selected).encode()
    lesson, = selected["lessons"]
    return dict(id=lesson["id"], contains_manual="caching" in lesson["tags"], status=lesson["status"],
                bytes=len(raw), digest=hashlib.sha256(raw).hexdigest())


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
    knowledge = json.loads(git("show", f"{anchor}:rsi/knowledge.json"))
    fixture_tree = "benchmarks/fixtures/node"
    if git("diff", "--name-only", anchor, "--", fixture_tree).strip():
        raise ValueError("repository fixture differs from the frozen revision")
    started = perf_counter()
    broad = scan(ROOT / fixture_tree)
    rows = {name: evaluate(name, broad, knowledge) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["bytes"] <= contract["max_bytes"]
                     and (row["digest"] == prior[name]["digest"] if name in contract["unchanged"]
                          else row["id"] == contract["ids"][name] if name in contract["ids"]
                          else row["contains_manual"] is True)
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
