"""Measure bounded ancestry reuse while preserving deep audit results."""

import argparse
from collections import Counter
from copy import deepcopy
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
from scripts import rsi

SUITE = "bounded-audit-ancestry"
PROTOCOL = "rsi/ancestry-audit-protocol-v1.json"
HARNESS = "benchmarks/rsi_ancestry_audit.py"
TARGET = "cache-capacity-replay"


def evaluate(name, history):
    active = deepcopy(history)
    entries = active["hypotheses"]
    completed = [key for key in entries if entries[key]["status"] in {"accepted", "rejected"} and key != TARGET]
    if name == "small":
        active["hypotheses"] = {TARGET: entries[TARGET]}
    elif name not in {"full", "quick"}:
        active["hypotheses"] = {key: entries[key] for key in (TARGET, *completed[:10])}
    commands = Counter()
    base_git, base_report = rsi.git, rsi.report_bytes
    entry = entries[TARGET]
    path = ROOT / entry["evidence"]
    replacement = None
    if name in {"tree", "reversed", "missing"}:
        item = load(path)
        values = {
            "tree": lambda: base_git("rev-parse", f"{entry['protocol_anchor']}^{{tree}}").decode().strip(),
            "reversed": lambda: entry["protocol_anchor"],
            "missing": lambda: "0" * 40,
        }
        item["candidate_base"] = values[name]()
        replacement = as_json(item).encode()
        entry["evidence_sha256"] = hashlib.sha256(replacement).hexdigest()

    def counted(*args, **kwargs):
        commands[args[0]] += 1
        if args[0] == "rev-list":
            if name == "short-history":
                return base_git("rev-list", "--parents", "--max-count=1", "HEAD")
            if name == "history-unavailable":
                raise subprocess.CalledProcessError(2, args)
            if name == "malformed-history":
                return b"invalid commit graph\n"
        return base_git(*args, **kwargs)

    def reader(artifact):
        return replacement if replacement is not None and artifact == path else base_report(artifact)

    started = perf_counter()
    with patch("scripts.rsi.git", new=counted), patch("scripts.rsi.report_bytes", new=reader):
        report = rsi.audit(active, verify=name != "quick")
    return dict(report=report, git_calls=sum(commands.values()), history_calls=commands["rev-list"],
                elapsed_ms=round((perf_counter() - started) * 1000))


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
    history = json.loads(git("show", f"{anchor}:rsi/state.json"))
    started = perf_counter()
    rows = {name: evaluate(name, history) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["report"] == prior[name]["report"]
                     and row["history_calls"] == (0 if name in contract["simple"] else 1)
                     and (row["git_calls"] == prior[name]["git_calls"] if name in contract["simple"]
                          else row["git_calls"] == prior[name]["git_calls"] + 1 if name in contract["fallback"]
                          else 2 * row["git_calls"] <= prior[name]["git_calls"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
