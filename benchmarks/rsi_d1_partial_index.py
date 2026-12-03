"""Compare local D1 row and storage counters for full and partial indexes."""

import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "d1-partial-index-tradeoff"
PROTOCOL = "rsi/d1-partial-index-protocol-v1.json"
HARNESS = "benchmarks/rsi_d1_partial_index.py"
LAB = "benchmarks/d1_local"
INPUTS = tuple(f"{LAB}/{name}" for name in ("package.json", "package-lock.json", "run.mjs", "fixture.mjs"))


def measure(contract):
    location = os.environ.get("FRUGAL_D1_NODE_ROOT")
    if not location:
        raise ValueError("FRUGAL_D1_NODE_ROOT must point to the installed, locked D1 benchmark dependencies")
    installed = Path(location)
    lab = ROOT / LAB
    if (installed / "package-lock.json").read_bytes() != (lab / "package-lock.json").read_bytes():
        raise ValueError("install the locked D1 benchmark dependencies")
    package = json.loads((installed / "node_modules/miniflare/package.json").read_text())
    if package["version"] != contract["miniflare"]:
        raise ValueError("Miniflare version differs from the frozen protocol")
    settings = dict(os.environ, FRUGAL_D1_NODE_ROOT=str(installed.resolve()))
    output = subprocess.check_output(["node", str(lab / "run.mjs")], env=settings, timeout=45)
    return json.loads(output)


def compare(rows, baseline, contract):
    for name, row in rows.items():
        old = baseline[name]
        unindexed, full, partial = (row[key] for key in ("unindexed", "full", "partial"))
        if (unindexed != old["unindexed"] or full != old["full"] or old["partial"] is not None
                or partial is None or not all(partial[key] == full[key] == unindexed[key]
                for key in ("outputs", "active_rows", "archive_rows", "final_rows"))
                or partial["final_rows"] != contract["final_rows"]):
            return False
        before, conventional, candidate = (arm["stage"] for arm in (unindexed, full, partial))
        if not (
            candidate["active_listing"]["reads"] * contract["active_read_factor"] <= before["active_listing"]["reads"]
            and candidate["active_listing"]["reads"] <= conventional["active_listing"]["reads"] + contract["full_read_margin"]
            and candidate["archive_listing"]["reads"] >= conventional["archive_listing"]["reads"] * contract["archive_regression_factor"]
            and candidate["archive_ingest"]["writes"] == before["archive_ingest"]["writes"]
            and candidate["archive_ingest"]["writes"] * contract["archive_write_factor"] <= conventional["archive_ingest"]["writes"]
            and candidate["active_ingest"]["writes"] == conventional["active_ingest"]["writes"] > before["active_ingest"]["writes"]
            and candidate["migration"]["bytes"] <= conventional["migration"]["bytes"]
        ):
            return False
        if name == "5":
            base_bytes = before["seed"]["bytes"]
            if (candidate["migration"]["bytes"] - base_bytes) * contract["small_storage_factor"] > (
                    conventional["migration"]["bytes"] - base_bytes):
                return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
