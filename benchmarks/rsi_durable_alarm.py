"""Measure duplicate Durable Object alarm writes in a local runtime."""

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "durable-object-alarm-write-dedup"
PROTOCOL = "rsi/durable-alarm-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_alarm.py"
LOCK = "benchmarks/d1_local/package-lock.json"
LAB = "benchmarks/durable_local"
INPUTS = (LOCK, f"{LAB}/alarm_fixture.mjs", f"{LAB}/alarm_run.mjs")


def measure(contract):
    location = os.environ.get("FRUGAL_D1_NODE_ROOT")
    if not location:
        raise ValueError("FRUGAL_D1_NODE_ROOT must point to the installed locked Miniflare dependencies")
    installed = Path(location)
    if (installed / "package-lock.json").read_bytes() != (ROOT / LOCK).read_bytes():
        raise ValueError("install the locked Miniflare benchmark dependencies")
    package = json.loads((installed / "node_modules/miniflare/package.json").read_text())
    if package["version"] != contract["miniflare"]:
        raise ValueError("Miniflare version differs from the frozen protocol")
    settings = dict(os.environ, FRUGAL_D1_NODE_ROOT=str(installed.resolve()))
    output = subprocess.check_output(["node", str(ROOT / LAB / "alarm_run.mjs")], env=settings, timeout=30)
    return json.loads(output)


def expected(contract, arm):
    return {name: dict(reads=row[arm][0], writes=row[arm][1], states=row["states"] * row.get("repeat", 1),
                      **({"evicted": True} if name == "cold" else {}))
            for name, row in contract["cases"].items()}


def compare(rows, reference, contract):
    return (reference["candidate"] is None and rows["baseline"] == reference["baseline"] == expected(contract, "baseline")
            and rows["candidate"] == expected(contract, "candidate"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
