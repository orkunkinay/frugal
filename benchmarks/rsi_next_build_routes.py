"""Measure build-time Next.js route discovery against an offline catalog."""

import json
from os import environ
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "next-static-route-catalog"
PROTOCOL = "rsi/next-build-routes-protocol-v1.json"
HARNESS = "benchmarks/rsi_next_build_routes.py"
DIR = "benchmarks/next_build_local"
RUNNER = f"{DIR}/routes.mjs"
LOCK = f"{DIR}/package-lock.json"
INPUTS = (RUNNER, LOCK, f"{DIR}/package.json")


def measure(contract):
    configured = environ.get("FRUGAL_NEXT_BUILD_ROOT")
    if not configured:
        raise ValueError("FRUGAL_NEXT_BUILD_ROOT must point to the locked Next.js fixture installation")
    installed = Path(configured).resolve()
    if (installed / "package-lock.json").read_bytes() != (ROOT / LOCK).read_bytes():
        raise ValueError("install the matching locked Next.js fixture dependencies")
    for library, version in contract["libraries"].items():
        actual = json.loads((installed / "node_modules" / library / "package.json").read_text())["version"]
        if actual != version:
            raise ValueError("Next.js fixture library version differs from the frozen protocol")
    env = dict(environ, FRUGAL_NEXT_BUILD_ROOT=str(installed))
    mode = "top-down" if "--baseline-only" in sys.argv else "snapshot"
    output = subprocess.check_output(["node", ROOT / RUNNER, mode], timeout=145, env=env)
    return json.loads(output)


def compare(rows, baseline, contract):
    for name, expected in contract["requests_and_bytes"].items():
        for arm, row in enumerate((baseline[name], rows[name])):
            calls = row["calls"]
            if [len(calls), sum(event["body_bytes"] for event in calls), row["build_ok"]] != expected[arm]:
                return False
    original, revised = baseline["catalog"], rows["catalog"]
    expected_paths = contract["required_paths"]
    return (original["paths"] == revised["paths"] == rows["empty-group"]["paths"] == expected_paths
            and original["content_hash"] == revised["content_hash"] == rows["empty-group"]["content_hash"]
            and all(row["page_content_preserved"] and row["fallback"] is False
                    for row in (original, revised, rows["empty-group"], rows["truncated-publication"]))
            and baseline["empty-group"]["failure"] == "empty-child-parameter-list"
            and baseline["truncated-publication"] == original
            and rows["truncated-publication"]["paths"] == expected_paths[:-1]
            and rows["truncated-publication"]["content_hash"] != original["content_hash"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
