"""Test whether one clock reduces physical fetches for the same cache key."""

from functools import partial
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "tanstack-shared-polling-wire-savings"
PROTOCOL = "rsi/tanstack-shared-polling-protocol-v1.json"
HARNESS = "benchmarks/rsi_tanstack_shared_polling.py"
RUNNER = "benchmarks/tanstack_local/polling.mjs"
LOCK = "benchmarks/tanstack_local/package-lock.json"
INPUTS = (RUNNER, LOCK, "benchmarks/tanstack_local/package.json")


def measure(contract, strategy):
    location = os.environ.get("FRUGAL_TANSTACK_NODE_ROOT")
    if not location:
        raise ValueError("FRUGAL_TANSTACK_NODE_ROOT must point to the installed TanStack benchmark")
    installed = Path(location).resolve()
    if (installed / "package-lock.json").read_bytes() != (ROOT / LOCK).read_bytes():
        raise ValueError("install the locked TanStack benchmark")
    package = json.loads((installed / "node_modules/@tanstack/query-core/package.json").read_text())
    if package["version"] != contract["library_version"]:
        raise ValueError("TanStack Query Core version differs from the protocol")
    environment = dict(PATH=os.environ["PATH"], NODE_ENV="production", FRUGAL_TANSTACK_NODE_ROOT=str(installed))
    output = subprocess.check_output(["node", str(ROOT / RUNNER), strategy], env=environment, timeout=30)
    return json.loads(output)


def compare(rows, baseline, contract):
    for name, expected in contract["checks"].items():
        before, after = baseline[name], rows[name]
        if ([len(before["fetches"]), before["registrations"], after["registrations"]] != expected
                or not before["sampled"] or before["ticks"] < len(before["fetches"])):
            raise ValueError("local timer control differs from the expected environment")
    if any(row["sampled"] != baseline[name]["sampled"] for name, row in rows.items()):
        raise ValueError("candidate did not receive the frozen observation workload")
    if any(row["samples_sha256"] != baseline[name]["samples_sha256"]
           or row["registrations"] > baseline[name]["registrations"]
           or len(row["fetches"]) > len(baseline[name]["fetches"]) for name, row in rows.items()):
        return False
    return sum(len(baseline[name]["fetches"]) - len(row["fetches"]) for name, row in rows.items()) >= contract["minimum_fetch_savings"]


if __name__ == "__main__":
    strategy = "individual" if "--baseline-only" in sys.argv else "shared"
    run(ROOT, SUITE, PROTOCOL, HARNESS, partial(measure, strategy=strategy), compare, inputs=INPUTS, description=__doc__)
