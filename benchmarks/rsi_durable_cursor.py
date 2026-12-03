"""Compare final cursor counters for three equivalent pagination strategies."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.local_miniflare import LOCK, run_lab

SUITE = "durable-object-bounded-cursor"
PROTOCOL = "rsi/durable-cursor-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_cursor.py"
RUNNER = "benchmarks/durable_local/cursor_run.mjs"
INPUTS = (LOCK, "benchmarks/local_miniflare.py", RUNNER, "benchmarks/durable_local/cursor_fixture.mjs")


def measure(contract):
    return run_lab(ROOT, RUNNER, contract["miniflare"])


def compare(rows, reference, contract):
    base, bounded, indexed = (rows[key] for key in ("baseline", "bounded", "indexed"))
    if (base != reference["baseline"] or reference["bounded"] is not None or reference["indexed"] is not None
            or not bounded or not indexed):
        return False
    for name, expected in contract["pages"].items():
        for arm in (base, bounded, indexed):
            row = arm["cases"][name]
            if not (row["items"] == expected["items"] and row["has_more"] is expected["has_more"]
                    and 0 <= row["initial"] <= row["reads"] and row["writes"] == 0):
                return False
        before, page, ordered = (arm["cases"][name] for arm in (base, bounded, indexed))
        if not (before["yielded"] == expected["all"] and before["reads"] == expected["reads"]
                and page["yielded"] == ordered["yielded"] == min(expected["all"], contract["sentinel_limit"])
                and ordered["reads"] <= contract["sentinel_limit"]
                and (name == "primary" or page["reads"] >= contract["table_rows"])):
            return False
    return (bounded["cases"]["primary"]["reads"] == contract["sentinel_limit"]
            and base["cases"]["primary"]["initial"] == 1
            and base["insert_writes"] == bounded["insert_writes"] == 1
            and indexed["insert_writes"] == contract["indexed_insert_writes"]
            and indexed["loaded"] == bounded["size"] == base["size"] == base["loaded"]
            and indexed["size"] > base["size"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
