"""Check documented D1 storage and database inventory tariffs in one model."""

from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices, quote
from engine.data import as_json, load

SUITE = "d1-storage-database-tariff"
PROTOCOL = "rsi/d1-storage-price-protocol-v1.json"
HARNESS = "benchmarks/rsi_d1_storage_prices.py"
PROFILE = "cloudflare-d1-storage-paid"
WORKERS = "cloudflare-workers-paid"
DATE = "2026-12-03"


def usage(storage, databases):
    return {"inventory/d1_storage_gb_month": dict(unit="GB-month", value=storage),
            "inventory/d1_databases": dict(unit="count", value=databases)}


def report(result):
    return [None if result["modeled_total"] is None else format(result["modeled_total"].normalize(), "f"),
            result["unknown"], result["stale"]]


def measure(contract):
    book = load(ROOT / "pricing/catalog.json")
    profiles = prices(book)
    current = {"workers/requests": dict(unit="count", value=15000000),
               "workers/cpu_ms": dict(unit="ms", value=30000000),
               "workers/d1_rows_read": dict(unit="count", value=25001000000),
               "workers/d1_rows_written": dict(unit="count", value=51000000)}
    prior = quote(profiles, {"workers": WORKERS}, current, "USD", "2026-11-30")
    rows = {"existing": dict(quote=report(prior),
                             digest=sha256(as_json({key: value for key, value in profiles.items() if key != PROFILE}).encode()).hexdigest())}
    if PROFILE not in profiles:
        return dict(rows, **dict.fromkeys(set(contract["scenarios"]) - rows.keys()))
    inventory = {"inventory": PROFILE}
    rows["sources"] = dict(from_urls=profiles[PROFILE]["sources"], retrieved=profiles[PROFILE]["retrieved"], revision=book["revision"])
    rows["allowance"] = report(quote(profiles, inventory, usage(5, 100000), "USD", DATE))
    rows["database-example"] = report(quote(profiles, inventory, usage(0, 100020), "USD", DATE))
    rows["storage-only"] = report(quote(profiles, inventory, usage("7.5", 0), "USD", DATE))
    rows["joint"] = report(quote(profiles, dict(inventory, workers=WORKERS), dict(current, **usage("7.5", 100020)), "USD", DATE))
    rows["unknown-count"] = report(quote(profiles, inventory, usage("7.5", None), "USD", DATE))
    rows["stale"] = report(quote(profiles, inventory, usage(5, 100000), "USD", "2027-03-01"))
    invalid = usage(5, 100000)
    invalid["inventory/d1_storage_gb_month"]["unit"] = "bytes"
    try:
        rows["bad-unit"] = report(quote(profiles, inventory, invalid, "USD", DATE))
    except ValueError:
        rows["bad-unit"] = "invalid"
    return rows


def compare(rows, baseline, contract):
    return (rows["existing"] == baseline["existing"] and all(rows[name] == expected and baseline[name] is None
                for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
