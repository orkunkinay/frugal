"""Check bounded lesson selection from existing scan and trace evidence."""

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
from scripts import rsi

PROTOCOL = "rsi/guided-memory-protocol-v1.json"
HARNESS = "benchmarks/rsi_guided_memory.py"


def fixture(name):
    report = dict(version=1, scope="repository", providers={}, findings=[])
    tags, statuses, limit = [], [], 1
    if name == "cloudflare-brief":
        report["providers"] = ["cloudflare"]
    elif name == "supabase-trace":
        report = dict(version=1, scope="static-imports", services={"supabase": {"kind": "import"}}, findings=[])
    elif name == "python-loop":
        report["providers"] = {"postgres": []}
        report["findings"] = [{"rule": "loop-query", "path": "job.py"}]
        limit = 2
    elif name == "failed-runtime":
        report["findings"] = [{"rule": "unbounded-loop"}]
        statuses = ["rejected"]
    elif name == "unknown-signals":
        report["providers"] = {"irrelevant-provider": []}
        report["findings"] = [{"rule": "unknown", "evidence": "forecast caching billing"}]
    elif name == "manual-plus-scan":
        tags = ["forecast"]
    elif name == "wrong-report":
        report["scope"] = "invoices"
    return report, tags, limit, statuses


EXPECTED = {
    "cloudflare-brief": dict(tags=["cloudflare"], ids=["cloudflare-analytics-estimates"]),
    "supabase-trace": dict(tags=["database", "supabase"], ids=["supabase-egress-inclusive-totals"]),
    "python-loop": dict(tags=["analysis", "database"], ids=["ambleout-source-rendering-evidence", "python-iteration-fanout"]),
    "failed-runtime": dict(tags=["overhead", "reliability"], ids=["probe-before-every-admission"]),
    "unknown-signals": dict(tags=[], ids=[]),
    "manual-plus-scan": dict(tags=["forecast"], ids=["event-conditioned-forecast"]),
    "wrong-report": dict(invalid=True),
}


def evaluate(name, knowledge, baseline_only):
    report, tags, limit, statuses = fixture(name)
    if baseline_only:
        return dict(manual=[row["id"] for row in rsi.retrieve(knowledge, tags, limit, statuses=statuses)])
    try:
        selected = rsi.retrieve_from_scan(knowledge, report, tags, limit, statuses=statuses)
    except ValueError:
        return dict(invalid=True)
    return dict(tags=selected["tags"], ids=[item["id"] for item in selected["lessons"]])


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
    protocol = load(ROOT / PROTOCOL)
    knowledge = json.loads(git("show", f"{protocol['knowledge']}:rsi/knowledge.json"))
    names = protocol["suites"]["guided-memory"]["scenarios"]
    started = perf_counter()
    rows = {name: dict(expected=EXPECTED[name], observed=evaluate(name, knowledge, args.baseline_only)) for name in names}
    passed = None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values())
    print(as_json(dict(version=1, suite="guided-memory", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
