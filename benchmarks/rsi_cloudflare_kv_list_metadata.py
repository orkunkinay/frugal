"""Test whether KV listing metadata can replace reviewed summary reads."""

from os import environ
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.local_miniflare import LOCK, run_lab
from engine.cost import prices, quote
from engine.data import load

SUITE = "cloudflare-kv-list-metadata"
PROTOCOL = "rsi/cloudflare-kv-list-metadata-protocol-v1.json"
HARNESS = "benchmarks/rsi_cloudflare_kv_list_metadata.py"
RUNNER = "benchmarks/d1_local/kv_list_run.mjs"
INPUTS = (LOCK, RUNNER, "benchmarks/d1_local/kv_list_worker.mjs",
          "benchmarks/d1_local/package.json", "benchmarks/local_miniflare.py")


def estimate(profiles, row, contract):
    scenarios = {}
    for name, (copies, listings, migrate) in contract["monthly_assumptions"].items():
        counters = row["counters"]
        quantities = dict(kv_keys_read=10_000_000 + counters["reads"] * listings * copies,
                          kv_keys_written=1_000_000 + row["projectedKeys"] * migrate * copies,
                          kv_list_requests=1_000_000 + counters["lists"] * listings * copies)
        usage = {f"kv/{meter}": dict(unit="count", value=value) for meter, value in quantities.items()}
        result = quote(profiles, {"kv": "cloudflare-kv-paid-usage"}, usage, "USD", contract["as_of"])
        scenarios[name] = format(result["modeled_total"].normalize(), "f")
    return scenarios


def measure(contract):
    rows = run_lab(ROOT, RUNNER, contract["miniflare"])
    profiles = prices(load(ROOT / "pricing/catalog.json"))
    rows["stable-catalog"]["operation_charges"] = estimate(profiles, rows["stable-catalog"], contract)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["controls"].items():
        for arm, row in enumerate((baseline[name], rows[name])):
            calls = row["counters"]
            if [row["status"], len(row["response"]), calls["lists"], calls["reads"], row["projectedKeys"]] != expected[arm]:
                return False
        if (rows[name]["response"] == baseline[name]["response"]) != expected[2]:
            return False
    stable, original = rows["stable-catalog"], baseline["stable-catalog"]
    mixed = rows["rolling-migration"]
    unsafe = rows["blind-projection-counterexample"]["response"]
    return (stable["operation_charges"] == contract["charges"][1]
            and original["operation_charges"] == contract["charges"][0]
            and stable["counters"]["listedBytes"] > original["counters"]["listedBytes"]
            and stable["counters"]["listedBytes"] - original["counters"]["listedBytes"] < original["counters"]["valueBytes"]
            and stable["counters"]["valueBytes"] == 0 and 0 < stable["addedBytes"] < 1024
            and all(row["title"] != "private" for row in stable["response"])
            and mixed["response"][-1]["title"] == "🚲" * 280
            and [row["revision"] for row in unsafe] == [0, 0]
            and [row["revision"] for row in rows["current-required"]["response"]] == [7, 7])


if __name__ == "__main__":
    environ["FRUGAL_KV_LIST_MODE"] = "values" if "--baseline-only" in sys.argv else "metadata"
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
