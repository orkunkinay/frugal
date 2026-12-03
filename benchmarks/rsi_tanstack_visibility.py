"""Check when pausing native background polling satisfies observed freshness."""

from functools import partial
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "tanstack-visibility-freshness-tradeoffs"
PROTOCOL = "rsi/tanstack-visibility-protocol-v1.json"
HARNESS = "benchmarks/rsi_tanstack_visibility.py"
RUNNER = "benchmarks/tanstack_local/focus_refresh.mjs"
LOCK = "benchmarks/tanstack_local/package-lock.json"
INPUTS = (RUNNER, LOCK, "benchmarks/tanstack_local/package.json")


def measure(contract, policy):
    path = os.environ.get("FRUGAL_TANSTACK_NODE_ROOT")
    if not path:
        raise ValueError("FRUGAL_TANSTACK_NODE_ROOT must point to the installed TanStack benchmark")
    installed = Path(path).resolve()
    if (installed / "package-lock.json").read_bytes() != (ROOT / LOCK).read_bytes():
        raise ValueError("install the locked TanStack benchmark")
    package = json.loads((installed / "node_modules/@tanstack/query-core/package.json").read_text())
    if package["version"] != contract["library_version"]:
        raise ValueError("TanStack Query Core version differs from the protocol")
    env = dict(PATH=os.environ["PATH"], NODE_ENV="production", NODE_NO_WARNINGS="1",
               FRUGAL_TANSTACK_NODE_ROOT=str(installed))
    return json.loads(subprocess.check_output(["node", str(ROOT / RUNNER), policy], env=env, timeout=30))


def eligible(before, after):
    return (before["complete"] and after["complete"] and not before["failures"] and not after["failures"]
            and len(after["operations"]) < len(before["operations"]))


def compare(rows, baseline, contract):
    if any(len(row["waits"]) != len(baseline[name]["waits"]) or row["complete"] != baseline[name]["complete"]
           or row["failures"] != row["waits"].count(None) for name, row in rows.items()):
        raise ValueError("demand or outcomes differ from the experiment shape")
    for name, expected in contract["controls"].items():
        old, new = baseline[name], rows[name]
        after = [len(old["operations"]), len(new["operations"]), old["failures"], new["failures"], eligible(old, new)]
        if after != expected:
            return False
    mixed = [name for name in rows if name.startswith("window-")]
    return (sum(eligible(baseline[name], rows[name]) for name in mixed) >= contract["minimum_eligible"]
            and sum(rows[name]["failures"] > baseline[name]["failures"] for name in mixed)
            >= contract["minimum_freshness_failures"])


if __name__ == "__main__":
    policy = "background" if "--baseline-only" in sys.argv else "paused"
    run(ROOT, SUITE, PROTOCOL, HARNESS, partial(measure, policy=policy), compare, inputs=INPUTS, description=__doc__)
