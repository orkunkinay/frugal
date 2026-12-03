"""Measure catalog manifest refresh over real HTTP/1.1 and HTTP/2 connections."""

import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "shard-manifest-http-transport"
PROTOCOL = "rsi/shard-transport-protocol-v1.json"
HARNESS = "benchmarks/rsi_shard_transport.py"
RUNNER = "benchmarks/shard_transport.mjs"


def measure(contract):
    version = subprocess.check_output(["node", "--version"], text=True, timeout=8).strip()
    if version.split(".")[0] != f"v{contract['node_major']}":
        raise ValueError("local HTTP transport fixture needs the frozen Node major version")
    modes = ("conditional-groups",) if "--baseline-only" in sys.argv else ("manifest", "conditional-manifest")
    rows = {}
    for name, (protocol, case, _, _, _) in contract["cases"].items():
        rows[name] = {"node_version": version}
        for mode in modes:
            output = subprocess.check_output(["node", ROOT / RUNNER, protocol, mode, case], timeout=8)
            rows[name][mode] = json.loads(output)
    return rows


def compare(rows, baseline, contract):
    for name, (_, _, responses, descriptor_status, direction) in contract["cases"].items():
        before = baseline[name]["conditional-groups"]
        plain, conditional = (rows[name][key] for key in ("manifest", "conditional-manifest"))
        trio = (before, plain, conditional)
        if not all(row["output_matches"] and row["response_bytes"] > row["body_bytes"] for row in trio):
            return False
        if (rows[name]["node_version"] != baseline[name]["node_version"]
                or [row["requests"] for row in trio] != responses
                or [row["descriptor_status"] for row in trio] != [200, 200, descriptor_status]):
            return False
        difference = plain["response_bytes"] - before["response_bytes"]
        if not {"lower": difference < 0, "higher": difference > 0}[direction]:
            return False
        if descriptor_status == 304:
            if conditional["body_bytes"] != 0 or conditional["response_bytes"] >= min(
                before["response_bytes"], plain["response_bytes"]
            ):
                return False
        elif conditional != plain:
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=(RUNNER,), description=__doc__)
