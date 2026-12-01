"""Verify the repository history referenced by local experiment reports."""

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
from scripts.rsi import verdict

PROTOCOL = "rsi/provenance-protocol-v1.json"
HARNESS = "benchmarks/rsi_provenance.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def object_at(ref):
    return git("rev-parse", ref).decode().strip()


def decide(state, evidence, entry):
    try:
        return "accepted" if verdict(state, evidence, entry) else "rejected"
    except (ValueError, KeyError, subprocess.SubprocessError):
        return "invalid"


def check(name, history, state):
    if name == "recorded-decisions":
        entries = {key: item for key, item in state["hypotheses"].items() if item.get("evidence")}
        outcomes = {key: decide(state, json.loads(git("show", f"{history}:{entry['evidence']}")), entry)
                    for key, entry in entries.items()}
        return outcomes, {key: entry["status"] for key, entry in entries.items()}
    entry = state["hypotheses"]["repeated-price-evaluation"]
    evidence = json.loads(git("show", f"{history}:{entry['evidence']}"))
    if name == "missing-revision":
        evidence.pop("candidate_base")
    else:
        evidence["candidate_base"] = {
            "abbreviated-revision": evidence["candidate_base"][:7],
            "absent-object": "0" * 40,
            "noncommit-object": object_at(history + "^{tree}"),
            "pre-protocol": object_at(entry["protocol_anchor"] + "^"),
            "pre-baseline": entry["protocol_anchor"],
        }[name]
    return decide(state, evidence, entry), "invalid"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = object_at(args.anchor + "^{commit}")
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(pinned)
    protocol = load(ROOT / PROTOCOL)
    history = protocol["history"]
    state = json.loads(git("show", f"{history}:rsi/state.json"))
    started = perf_counter()
    rows = {}
    for name in protocol["suites"]["evidence-provenance"]["scenarios"]:
        result, expected = check(name, history, state)
        rows[name] = dict(baseline=result, expected=expected) if args.baseline_only else dict(observed=result)
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/evidence-provenance-baseline.json")["rows"]
        passed = all(row["observed"] == baseline[name]["expected"] for name, row in rows.items())
    print(as_json(dict(version=1, suite="evidence-provenance", protocol_anchor=anchor,
                       protocol_digest=digest.hexdigest(),
                       candidate_base=object_at("HEAD"), candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
