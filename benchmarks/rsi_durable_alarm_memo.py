"""Test instance-local alarm reuse across resets and real local delivery."""

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_durable_alarm import LAB, LOCK, expected

SUITE = "durable-object-alarm-memo"
PROTOCOL = "rsi/durable-alarm-memo-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_alarm_memo.py"
INPUTS = (LOCK, "benchmarks/rsi_durable_alarm.py", *(f"{LAB}/{name}.mjs" for name in
          ("alarm_fixture", "alarm_candidate", "alarm_memo_fixture", "alarm_memo_run")))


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
    output = subprocess.check_output(["node", str(ROOT / LAB / "alarm_memo_run.mjs")], env=settings, timeout=30)
    return json.loads(output)


def compare(rows, reference, contract):
    fire = contract["fire"]
    control = dict(expected(contract, "baseline"), fire=fire)
    candidate = dict(expected(contract, "candidate"), fire=fire)
    return reference["candidate"] is None and rows == {"baseline": control, "candidate": candidate} and reference["baseline"] == control


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
