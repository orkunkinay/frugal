"""Replay scoped single-key and bulk reads in a local Workers runtime."""

from functools import partial
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.local_miniflare import LOCK, run_lab
from engine.cost import prices, quote
from engine.data import load

SUITE = "cloudflare-kv-read-shapes"
PROTOCOL = "rsi/cloudflare-kv-read-shapes-protocol-v1.json"
HARNESS = "benchmarks/rsi_cloudflare_kv_read_shapes.py"
RUNNER = "benchmarks/d1_local/kv_read_run.mjs"
INPUTS = (LOCK, RUNNER, "benchmarks/d1_local/kv_read_worker.mjs",
          "benchmarks/d1_local/package.json", "benchmarks/local_miniflare.py")


def measure(contract):
    rows = run_lab(ROOT, RUNNER, contract["miniflare"])
    profiles = prices(load(ROOT / "pricing/catalog.json"))
    for row in rows.values():
        modeled = {}
        for name, (base, multiplier) in contract["monthly_assumptions"].items():
            usage = {"kv/kv_keys_read": dict(unit="count", value=base + row["keys"] * multiplier)}
            price = quote(profiles, {"kv": "cloudflare-kv-paid-usage"}, usage, "USD", contract["as_of"])
            modeled[name] = format(price["modeled_total"].normalize(), "f")
        row["modeled_read_charges"] = modeled
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["controls"].items():
        before, after = baseline[name], rows[name]
        same = name != "raw-shape-counterexample"
        if (before["responses"] == after["responses"]) != same:
            return False
        fields = ("calls", "keys", "byScope", "maxKeys", "writes", "modeled_read_charges")
        if any([row[key] for key in fields] != expected[index] for index, row in enumerate((before, after))):
            return False
    scoped = rows["scoped-duplicates"]["responses"]
    changed = rows["separate-snapshots"]["responses"]
    failure = rows["independent-failure"]["responses"]
    before_shape = baseline["raw-shape-counterexample"]["responses"]
    after_shape = rows["raw-shape-counterexample"]["responses"]
    return (scoped == contract["scoped_responses"] and changed == contract["changed_responses"]
            and failure == contract["failure_responses"]
            and before_shape == contract["raw_single_response"] and after_shape == contract["raw_bulk_response"]
            and rows["cache-diagnostic"]["responses"] == before_shape * 2
            and [r["metadata"]["version"] for r in rows["chunked"]["responses"]] == list(range(105)))


if __name__ == "__main__":
    from os import environ

    environ["FRUGAL_KV_READ_MODE"] = "single" if "--baseline-only" in sys.argv else "bulk"
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
