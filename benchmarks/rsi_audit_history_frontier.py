"""Check selective extension of local audit ancestry against a pinned checkout."""

from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json, decode_json, load
from scripts import rsi

SUITE = "bounded-audit-history-frontier"
PROTOCOL = "rsi/audit-history-frontier-protocol-v1.json"
HARNESS = "benchmarks/rsi_audit_history_frontier.py"
TARGET = "offline-discovery-git-diff"


def observe(name, frozen, contract):
    state = deepcopy(frozen)
    decisions = state["hypotheses"]
    if name in {"recent", "one-old", "small"}:
        keys = contract["recent"] if name != "small" else [TARGET]
        if name == "one-old":
            keys = [*keys, contract["old"]]
        state["hypotheses"] = {key: decisions[key] for key in keys}
    counters = Counter()
    original_git, original_read = rsi.git, rsi.report_bytes
    path = ROOT / decisions[TARGET]["evidence"]
    replacement = None
    if name in {"tree-candidate", "reversed-candidate"}:
        after = load(path)
        after["candidate_base"] = (original_git("rev-parse", f"{after['candidate_base']}^{{tree}}").decode().strip()
                                   if name == "tree-candidate" else after["protocol_anchor"])
        replacement = as_json(after).encode()
        decisions[TARGET]["evidence_sha256"] = sha256(replacement).hexdigest()

    def counted(*args, **kwargs):
        if args[0] == "rev-list":
            if args[-1] == "HEAD":
                counters["initial"] += 1
                limit = "--max-count=1" if name == "short-graph" else args[2]
                payload = original_git(*args[:2], limit, contract["state_revision"], **kwargs)
                counters["initial_rows"] += len(payload.splitlines())
                return payload
            counters["extensions"] += 1
            counters["frontier_tips"] += len(args[3:])
            if name == "unavailable-extension":
                raise OSError("fixture extension unavailable")
            if name == "malformed-extension":
                return b"invalid commit graph\n"
            payload = original_git(*args, **kwargs)
            counters["extension_rows"] += len(payload.splitlines())
            return payload
        if args[0] == "merge-base" or args[:2] == ("cat-file", "-t"):
            counters["native"] += 1
        else:
            counters["blobs"] += 1
        return original_git(*args, **kwargs)

    def read(artifact):
        return replacement if replacement is not None and artifact == path else original_read(artifact)

    start = perf_counter_ns()
    with patch("scripts.rsi.git", new=counted), patch("scripts.rsi.report_bytes", new=read):
        result = rsi.audit(state, verify=name != "quick")
    elapsed_us = (perf_counter_ns() - start) // 1000
    fields = ("initial", "initial_rows", "extensions", "extension_rows", "frontier_tips", "native", "blobs")
    return dict(result=result, calls={field: counters[field] for field in fields}, elapsed_us=elapsed_us)


def measure(contract):
    frozen = decode_json(rsi.git("show", f"{contract['state_revision']}:rsi/state.json"))
    return {name: observe(name, frozen, contract) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        calls, old = row["calls"], baseline[name]["calls"]
        expected_issue = {TARGET: "frozen-check-failed"} if name in contract["edited"] else {}
        if (row["result"] != baseline[name]["result"] or row["result"]["issues"] != expected_issue
                or old["extensions"] != 0 or row["elapsed_us"] <= 0):
            return False
        if name in contract["ordinary"]:
            if calls != old:
                return False
        elif not (calls["initial"] == old["initial"] == 1
                  and calls["initial_rows"] == old["initial_rows"] == contract["initial_size"]
                  and calls["blobs"] == old["blobs"]
                  and calls["extensions"] == 1 and 1 <= calls["frontier_tips"] <= contract["max_frontier"]):
            return False
        elif name in contract["fallback"]:
            if calls["extension_rows"] != 0 or calls["native"] != old["native"]:
                return False
        elif not (0 < calls["extension_rows"] <= contract["max_extension"]
                  and old["native"] - calls["native"] >= contract["min_saved_native"]
                  and calls["native"] == int(name in contract["edited"])):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
