"""Check the provenance of a mutable test copy of a pinned baseline envelope."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json, decode_json
from engine.rsi_verification import commit_history, verdict
from scripts.rsi import frozen_blobs, git

SUITE = "paired-baseline-provenance"
PROTOCOL = "rsi/paired-baseline-protocol-v1.json"
HARNESS = "benchmarks/rsi_paired_baseline.py"
STATE = "4a0c985"
SHARED = "unused-loop-closure-signal"
LEGACY = "shared-frozen-benchmark-runner"


def evaluate(name, state, history):
    key = LEGACY if name == "legacy" else SHARED
    entry = state["hypotheses"][key]
    report = decode_json(git("show", f"{STATE}:{entry['evidence']}"))
    if name == "missing-reference":
        report.pop("baseline_commit")
    if name == "wrong-reference":
        report["baseline_commit"] = entry["protocol_anchor"]
    original = entry["baseline_commit"]
    old = git("rev-parse", entry["protocol_anchor"] + "^").decode().strip()
    alterations = {
        "wrong-suite": ("suite", "other-suite"),
        "wrong-anchor": ("protocol_anchor", old),
        "wrong-digest": ("protocol_digest", "0" * 64),
        "dirty": ("candidate_dirty", True),
        "paired-artifact": ("baseline_commit", original),
        "malformed-revision": ("candidate_base", "4a0c985"),
        "older-revision": ("candidate_base", old),
        "future-revision": ("candidate_base", report["candidate_base"]),
    }
    calls = 0

    def read(*args, **kwargs):
        nonlocal calls
        calls += 1
        return git(*args, **kwargs)

    def frozen(revisions):
        nonlocal calls
        calls += 1
        data = frozen_blobs(revisions)
        if name in alterations or name in {"unstated-verdict", "extra-scenario"}:
            baseline = decode_json(data[-1])
            if name == "unstated-verdict":
                del baseline["passed"]
            elif name == "extra-scenario":
                baseline["rows"]["other"] = {}
            else:
                field, value = alterations[name]
                baseline[field] = value
            data[-1] = as_json(baseline).encode()
        return data

    try:
        accepted = verdict(state, report, entry, root=ROOT, git=read, frozen_blobs=frozen, history=history)
    except (ValueError, KeyError):
        accepted = False
    return dict(accepted=accepted, git_calls=calls)


def measure(contract):
    state = decode_json(git("show", f"{STATE}:rsi/state.json"))
    history = commit_history(git)
    return {key: evaluate(key, state, history) for key in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (all(row["accepted"] is (key in contract["accepted"]) for key, row in rows.items())
            and all(rows[key]["git_calls"] <= baseline[key]["git_calls"] for key in contract["accepted"])
            and any(row["accepted"] and not rows[key]["accepted"] for key, row in baseline.items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
