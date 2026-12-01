"""Check whether a bounded retrieval can surface the relevant failed experiments."""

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
from scripts.rsi import retrieve

PROTOCOL = "rsi/memory-outcome-protocol-v1.json"
HARNESS = "benchmarks/rsi_memory_outcomes.py"
CASES = {
    "failed-retries": (["governor", "overhead", "reliability"], 1, ["rejected"], ["probe-before-every-admission"]),
    "failed-forecasts": (["forecast", "growth", "traffic"], 2, ["rejected"], ["regime-confirmation", "short-forecast-window"]),
    "conditional-crawlers": (["crawlers", "vercel"], 1, ["conditional"], ["origin-reuse"]),
    "no-matching-failure": (["deployment"], 2, ["rejected"], []),
    "default-selection": (["analysis", "git", "forecast"], 1, [], None),
}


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
    contract = load(ROOT / PROTOCOL)
    knowledge = json.loads(git("show", f"{contract['knowledge']}:rsi/knowledge.json"))
    names = contract["suites"]["memory-outcomes"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        tags, limit, statuses, expected = CASES[name]
        matches = (retrieve(knowledge, tags, limit) if args.baseline_only or not statuses
                   else retrieve(knowledge, tags, limit, statuses=statuses))
        encoded = as_json(matches).encode()
        rows[name] = dict(ids=[item["id"] for item in matches], outcomes=[item["status"] for item in matches],
                          expected=expected, statuses=statuses, limit=limit, bytes=len(encoded),
                          digest=hashlib.sha256(encoded).hexdigest())
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / "rsi/evidence/memory-outcomes-baseline.json")["rows"]["default-selection"]
        passed = (rows["default-selection"]["digest"] == prior["digest"]
                  and all(row["ids"] == row["expected"] and set(row["outcomes"]) <= set(row["statuses"])
                          for name, row in rows.items() if name != "default-selection"))
    print(as_json(dict(version=1, suite="memory-outcomes", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
