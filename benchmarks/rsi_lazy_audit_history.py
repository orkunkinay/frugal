"""Measure deep audit work when every decision fails cheaper local evidence checks."""

from hashlib import sha256
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import decode_json
from scripts import rsi

SUITE = "defer-audit-history-until-valid-report"
PROTOCOL = "rsi/lazy-audit-history-protocol-v1.json"
HARNESS = "benchmarks/rsi_lazy_audit_history.py"


def evaluate(name, state_commit):
    state = decode_json(rsi.git("show", f"{state_commit}:rsi/state.json"))
    decisions = {key: entry for key, entry in state["hypotheses"].items() if entry["status"] != "queued"}
    if name == "missing-report":
        for entry in decisions.values():
            entry["evidence"] = "rsi/evidence/local-unavailable-rsi-fixture.json"
    elif name in {"malformed-json", "invalid-envelope"}:
        raw = b"broken" if name == "malformed-json" else b'{"version":2}'
        for entry in decisions.values():
            entry["evidence_sha256"] = sha256(raw).hexdigest()
    elif name in {"checksum", "mixed"}:
        entries = list(decisions.values())[1:] if name == "mixed" else decisions.values()
        for entry in entries:
            entry["evidence_sha256"] = "0" * 64

    git_calls = []
    read_git = rsi.git

    def observed_git(*arguments, **kwargs):
        git_calls.append(": ".join(arguments[:2]))
        return read_git(*arguments, **kwargs)

    read = rsi.report_bytes
    substitute = name in {"malformed-json", "invalid-envelope"}

    def observed_report(path):
        return raw if substitute else read(path)

    with patch.object(rsi, "git", side_effect=observed_git), patch.object(rsi, "report_bytes", side_effect=observed_report) as reports:
        result = rsi.audit(state, verify=name != "quick")
        report_reads = reports.call_count
    return dict(outcome=result, git=git_calls, report_reads=report_reads)


def measure(contract):
    return {name: evaluate(name, contract["state_commit"]) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (all(dict(row, git=baseline[name]["git"]) == baseline[name] for name, row in rows.items())
            and all(rows[name]["git"] == baseline[name]["git"] for name in contract["preserve"])
            and all(not rows[name]["git"] and baseline[name]["git"]
                    and set(rows[name]["outcome"]["issues"].values()) == {issue}
                    for name, issue in contract["early_failures"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
