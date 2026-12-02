"""Verify bounded Git blob batching against the same pinned audit decisions."""

from collections import Counter
from contextlib import nullcontext
from copy import deepcopy
from hashlib import sha256
from importlib.util import find_spec
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import MAX_INPUT, as_json, decode_json, load
from scripts import rsi

SUITE = "audit-shared-pinned-blobs"
PROTOCOL = "rsi/audit-blob-batch-protocol-v1.json"
HARNESS = "benchmarks/rsi_audit_blob_batch.py"
TARGET = "offline-http-validator-replay"
BATCH_MODULE = "engine.rsi_blob_batch"
FAULT_OID = b"f" * 40


def observe(name, state, contract):
    state = deepcopy(state)
    target = state["hypotheses"][TARGET]
    if name == "small":
        state["hypotheses"] = {TARGET: target}
    revision = f"{target['baseline_commit']}:rsi/evidence/{TARGET}-baseline.json".encode()
    calls = Counter()
    original_git = rsi.git
    original_bytes = rsi.report_bytes
    evidence = None
    path = ROOT / target["evidence"]
    if name in {"changed-result", "checksum-failure"}:
        changed = load(path)
        changed["rows"]["warm"]["summary"][2] = 12
        evidence = as_json(changed).encode()
        if name == "changed-result":
            target["evidence_sha256"] = sha256(evidence).hexdigest()

    def read(artifact):
        return evidence if evidence is not None and artifact == path else original_bytes(artifact)

    def git(*args, input=None):
        batch = args[0] == "cat-file" and args[1:2] == ("--batch",)
        info = args[0] == "cat-file" and args[1:2] == ("--batch-check",)
        requested = input.splitlines() if batch or info else []
        packed = batch and all(b":" not in item for item in requested)
        calls["batch" if batch else "info" if info else "other"] += 1
        if packed:
            calls["packed_calls"] += 1
            calls["packed_objects"] += len(requested)
            calls["fault_requested"] += FAULT_OID in requested
            if name == "contents-unavailable":
                raise OSError("fixture packed read unavailable")
        if info and name == "metadata-unavailable":
            raise OSError("fixture Git metadata unavailable")
        if info and name == "malformed-metadata":
            return b"unexpected metadata\n"
        if name == "missing-blob":
            replacement = revision + b" missing\n"
        elif name == "oversize-blob":
            replacement = FAULT_OID + f" blob {MAX_INPUT + 1}\n".encode()
        else:
            replacement = None
        if replacement is not None and revision in requested:
            if batch:
                return replacement
            normal = original_git(*args, input=input).splitlines(keepends=True)
            normal[requested.index(revision)] = replacement
            return b"".join(normal)
        result = original_git(*args, input=input)
        if packed:
            calls["packed_output_bytes"] += len(result)
        return result

    available = find_spec(BATCH_MODULE) is not None
    context = (patch(f"{BATCH_MODULE}.AUDIT_BLOB_BUDGET", contract["small_budget"])
               if available and name == "limited-budget" else nullcontext())
    with context, patch("scripts.rsi.git", new=git), patch("scripts.rsi.report_bytes", new=read):
        start = perf_counter_ns()
        report = rsi.audit(state, verify=name != "quick")
        duration_us = (perf_counter_ns() - start) // 1000
    fields = ("batch", "info", "other", "packed_calls", "packed_objects", "packed_output_bytes", "fault_requested")
    return dict(report=report, commands={field: calls[field] for field in fields}, elapsed_us=duration_us)


def measure(contract):
    state = decode_json(rsi.git("show", f"{contract['state_revision']}:rsi/state.json"))
    return {name: observe(name, state, contract) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        current, old = row["commands"], baseline[name]["commands"]
        expected_issues = {TARGET: contract["issues"][name]} if name in contract["issues"] else {}
        if (row["report"] != baseline[name]["report"] or row["report"]["issues"] != expected_issues
                or current["other"] != old["other"] or current["fault_requested"] != 0
                or row["elapsed_us"] <= 0 or old["info"] != 0 or old["packed_calls"] != 0):
            return False
        if name in {"small", "quick"}:
            if current != old:
                return False
        elif name in contract["fallback"]:
            if current["batch"] != old["batch"] + int(name == "contents-unavailable") or current["info"] != 1:
                return False
        elif name == "limited-budget":
            if not (current["info"] == 1 and 1 < current["batch"] <= old["batch"] + 1
                    and current["packed_calls"] == 1 and 0 < current["packed_output_bytes"]
                    <= contract["small_budget"] + 128 * current["packed_objects"]):
                return False
        elif not (current["info"] == current["batch"] == current["packed_calls"] == 1
                  and old["batch"] >= contract["min_legacy_batches"] and current["packed_objects"] > 0):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
