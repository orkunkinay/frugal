"""Measure Git process cost while validating immutable evidence inputs."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts.rsi import verdict

PROTOCOL = "rsi/batch-input-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_inputs.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def evaluate(state, evidence, entry):
    with patch("scripts.rsi.subprocess.check_output", wraps=subprocess.check_output) as instrument:
        started = perf_counter()
        try:
            result = "accepted" if verdict(state, evidence, entry) else "rejected"
        except (ValueError, KeyError, subprocess.SubprocessError):
            result = "invalid"
        elapsed = round((perf_counter() - started) * 1000, 2)
    return dict(decision=result, git_calls=instrument.call_count, elapsed_ms=elapsed)


def fixture(name, history, state):
    if name == "historical-reports":
        rows = {}
        for key, entry in state["hypotheses"].items():
            if "evidence" in entry:
                evidence = json.loads(git("show", f"{history}:{entry['evidence']}"))
                rows[key] = evaluate(state, evidence, entry)
        return rows
    entry = dict(state["hypotheses"]["repeated-price-evaluation"])
    evidence = json.loads(git("show", f"{history}:{entry['evidence']}"))
    if name == "dirty-report":
        evidence["candidate_dirty"] = True
    elif name == "wrong-digest":
        evidence["protocol_digest"] = "0" * 64
    elif name == "missing-baseline":
        entry["baseline_commit"] = entry["protocol_anchor"]
    else:
        evidence["candidate_base"] = "0" * 40
    return evaluate(state, evidence, entry)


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
    names = protocol["suites"]["batch-evidence-inputs"]["scenarios"]
    history = protocol["history"]
    state = json.loads(git("show", f"{history}:rsi/state.json"))
    started = perf_counter()
    rows = {name: fixture(name, history, state) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/batch-evidence-inputs-baseline.json")["rows"]["historical-reports"]
        historic = rows["historical-reports"]
        passed = (historic.keys() == baseline.keys()
                  and all(row["decision"] == baseline[key]["decision"] and row["git_calls"] < baseline[key]["git_calls"]
                          for key, row in historic.items())
                  and all(rows[name]["decision"] == "invalid" for name in names if name != "historical-reports"))
    else:
        historical = rows["historical-reports"]
        assert all(row["decision"] == state["hypotheses"][key]["status"] for key, row in historical.items())
    print(as_json(dict(version=1, suite="batch-evidence-inputs", protocol_anchor=anchor,
                       protocol_digest=digest.hexdigest(), candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
