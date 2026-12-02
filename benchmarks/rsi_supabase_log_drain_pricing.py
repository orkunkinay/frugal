"""Price Supabase drain hours and separately rounded event packages."""

from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices, quote
from engine.data import as_json, load

SUITE = "supabase-drain-packaged-cost"
PROTOCOL = "rsi/supabase-log-drain-pricing-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_log_drain_pricing.py"
PROFILE = "supabase-log-drain"
DATE = "2026-12-02"


def fixture(name):
    drains, date = [(24, 0)], DATE
    if name == "full-cycle":
        drains = [(730, 800000)]
    elif name == "fractional-hour":
        drains = [("0.0001", 0)]
    elif name == "separate-drains":
        drains = [(1, 100000), (1, 100000)]
    elif name == "pooled-incorrectly":
        drains = [(2, 200000)]
    elif name == "event-edge":
        drains = [(1, 1000000)]
    elif name == "event-edge-plus-one":
        drains = [(1, 1000001)]
    elif name == "unknown-events":
        drains = [(1, None)]
    elif name == "stale":
        date = "2027-12-02"
    elif name == "empty":
        drains = [(0, 0)]
    accounts, usage = {}, {}
    for index, (hours, events) in enumerate(drains):
        alias = f"drain-{index + 1}"
        accounts[alias] = PROFILE
        usage[alias + "/hours"] = dict(unit="h", value=hours)
        usage[alias + "/events"] = dict(unit="count", value=events)
    if name == "egress-separate":
        usage["drain-1/egress_gb"] = dict(unit="GB", value=2)
    return accounts, usage, date


def values(result):
    def pretty(value):
        return None if value is None else format(Decimal(value).normalize(), "f")

    return [pretty(result["modeled_total"]), pretty(result["known_subtotal"]), result["unknown"], result["stale"],
            [pretty(item["meters"]["events"]["billable_quantity"]) for item in result["accounts"].values()]]


def measure(contract):
    catalog = load(ROOT / "pricing/catalog.json")
    profiles = prices(catalog)
    rows = {}
    for name in contract["expected"]:
        accounts, usage, date = fixture(name)
        rows[name] = values(quote(profiles, accounts, usage, "USD", date)) if PROFILE in profiles else None
    other = {key: value for key, value in profiles.items() if key != PROFILE}
    rows["catalog"] = dict(profile=profiles.get(PROFILE), revision=catalog["revision"],
                           others=sha256(as_json(other).encode()).hexdigest())
    return rows


def compare(rows, baseline, contract):
    row, old = rows["catalog"], baseline["catalog"]
    return (all(rows[name] == expected and baseline[name] is None for name, expected in contract["expected"].items())
            and row["profile"]["retrieved"] == DATE and row["profile"]["sources"] == contract["sources"]
            and old["profile"] is None and row["others"] == old["others"] and row["revision"] != old["revision"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
