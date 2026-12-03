"""Verify safe independent routing during a real local object gate."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.local_miniflare import LOCK, run_lab

SUITE = "durable-object-independent-routing"
PROTOCOL = "rsi/durable-independent-routing-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_independent_routing.py"
RUNNER = "benchmarks/durable_local/routing_run.mjs"
INPUTS = (LOCK, "benchmarks/local_miniflare.py", RUNNER, "benchmarks/durable_local/routing_fixture.mjs")


def measure(contract):
    return run_lab(ROOT, RUNNER, contract["miniflare"])


def compare(rows, reference, contract):
    old, new = rows["baseline"], rows["candidate"]
    if old != reference["baseline"] or new is None or reference["candidate"] is not None:
        return False
    for arm, result in rows.items():
        target = contract[arm]
        if not (result["forwarded"] == target["forwarded"] and result["early"] == target["early"]
                and result["summary_before_release"] is False and result["holds"] == 1
                and result["probes"] == [contract["probe"]] * contract["probe_count"]
                and all(result[name] == expected for name, expected in contract["responses"].items())):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
