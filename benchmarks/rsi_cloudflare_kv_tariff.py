"""Check the scoped Workers KV tariff against exact independent arithmetic."""

from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices, quote
from engine.data import as_json, load

SUITE = "cloudflare-kv-monthly-tariff"
PROTOCOL = "rsi/cloudflare-kv-tariff-protocol-v1.json"
HARNESS = "benchmarks/rsi_cloudflare_kv_tariff.py"
PROFILE = "cloudflare-kv-paid-usage"
WORKERS = "cloudflare-workers-paid"
ON = "2026-12-03"
METERS = dict(kv_keys_read="count", kv_keys_written="count", kv_keys_deleted="count",
              kv_list_requests="count", kv_storage_gb_month="GB-month",
              kv_full_month_namespaces="count", kv_direct_egress_gb="GB")


def display(value):
    return None if value is None else str(Fraction(value))


def rated(profiles, quantities, as_of=ON, include_workers=False):
    if PROFILE not in profiles:
        return None
    usage = {f"kv/{meter}": dict(unit=unit, value=value)
             for (meter, unit), value in zip(METERS.items(), quantities, strict=True)}
    accounts = {"kv": PROFILE}
    if include_workers:
        accounts["workers"] = WORKERS
        usage["workers/requests"] = dict(unit="count", value=11_000_000)
    result = quote(profiles, accounts, usage, "USD", as_of)
    meters = result["accounts"]["kv"]["meters"]
    return dict(total=display(result["modeled_total"]), known=display(result["known_subtotal"]),
                unknown=result["unknown"], stale=result["stale"],
                charges=[display(meters[key]["cost"]) for key in METERS],
                fee=display(result["accounts"]["kv"]["fixed"]))


def trial_controls(profiles, count):
    rng = Random(5503)
    controls, matched = [], 0
    allowances = (10_000_000, 1_000_000, 1_000_000, 1_000_000, 1, 1000, 0)
    slopes = tuple(map(Fraction, ("0.0000005", "0.000005", "0.000005", "0.000005", "0.50", "0.10", "0")))
    for _ in range(count):
        storage_hundredths = rng.randrange(0, 2301)
        storage = Fraction(storage_hundredths, 100)
        values = (rng.randrange(0, 22_000_000), *(rng.randrange(0, 3_500_000) for _ in range(3)),
                  storage, rng.randrange(0, 3300), rng.randrange(0, 8000))
        charges = [max(0, value - allowance) * slope
                   for value, allowance, slope in zip(values, allowances, slopes, strict=True)]
        expected = dict(total=str(sum(charges)), known=str(sum(charges)), unknown=[], stale=[],
                        charges=list(map(str, charges)), fee="0")
        controls.append(expected)
        inputs = [*values[:4], f"{storage_hundredths // 100}.{storage_hundredths % 100:02d}", *values[5:]]
        matched += rated(profiles, inputs) == expected
    return dict(matched=matched, trials=count, oracle=sha256(as_json(controls).encode()).hexdigest())


def measure(contract):
    catalog = load(ROOT / "pricing/catalog.json")
    profiles = prices(catalog)
    rows = {name: rated(profiles, *args) for name, args in contract["inputs"].items()}
    others = {key: value for key, value in profiles.items() if key != PROFILE}
    rows["catalog"] = dict(profile=profiles.get(PROFILE), revision=catalog["revision"],
                           others=sha256(as_json(others).encode()).hexdigest())
    rows["generated"] = trial_controls(profiles, contract["trials"])
    return rows


def compare(rows, baseline, contract):
    profile, old = rows["catalog"], baseline["catalog"]
    generated, previous = rows["generated"], baseline["generated"]
    return (all(baseline[key] is None and rows[key] == value
                for key, value in contract["expected"].items())
            and old["profile"] is None and profile["revision"] != old["revision"]
            and profile["others"] == old["others"]
            and profile["profile"]["retrieved"] == ON
            and profile["profile"]["sources"] == contract["sources"]
            and generated["matched"] == generated["trials"] == contract["trials"]
            and previous["matched"] == 0 and previous["oracle"] == generated["oracle"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
