"""Check locally modeled R2 charges against Cloudflare's documented examples."""

from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_billing_increments import rendered
from engine.cost import prices, quote
from engine.data import as_json, load

SUITE = "cloudflare-r2-rounded-catalog"
PROTOCOL = "rsi/cloudflare-r2-price-protocol-v1.json"
HARNESS = "benchmarks/rsi_cloudflare_r2_prices.py"
INPUTS = ("benchmarks/rsi_billing_increments.py",)
PROFILE = "cloudflare-r2"
AS_OF = "2026-12-02"
SOURCE = "https://developers.cloudflare.com/r2/pricing/"

STANDARD = dict(standard_storage_gb_month=1000, standard_class_a=1000, standard_class_b=1000000,
                standard_retrieval_gb=1000, direct_egress_gb=1000, buckets=1)
INFREQUENT = dict(infrequent_storage_gb_month=1000, infrequent_class_a=1000, infrequent_class_b=1000000,
                  infrequent_retrieval_gb=1000, direct_egress_gb=1000)
FIXTURES = {
    "published-standard": STANDARD,
    "published-infrequent": INFREQUENT,
    "published-assets": dict(standard_storage_gb_month=10, standard_class_a=100000, standard_class_b=300000000),
    "whole-object-holdout": dict(INFREQUENT, infrequent_retrieval_gb=1000000),
    "cross-allowances": dict(standard_storage_gb_month="10.01", standard_class_a=1000001, standard_class_b=10000001),
    "retrieval-and-buckets": dict(infrequent_retrieval_gb="1.1", buckets=100001),
    "shared-buckets": dict(standard_class_a=1000000, infrequent_class_a=1, standard_storage_gb_month=10,
                           infrequent_storage_gb_month=1, buckets=100001),
    "unknown-retrieval": dict(infrequent_class_b=1000000, infrequent_retrieval_gb=None),
    "separate-worker-cost": dict(requests=10000000),
    "stale-prices": dict(standard_class_b=10000001),
    "unit-mismatch": dict(standard_class_b=10000001),
}


def unit(meter):
    if meter.endswith("_gb_month"):
        return "GB-month"
    if meter.endswith("_gb"):
        return "GB"
    return "count"


def observe(profiles, name, values):
    present = PROFILE in profiles
    if not present:
        return dict(present=False)
    meters = {f"assets/{meter}": dict(unit=unit(meter), value=quantity) for meter, quantity in values.items()}
    if name == "unit-mismatch":
        meters["assets/standard_class_b"]["unit"] = "GB"
    try:
        result = quote(profiles, {"assets": PROFILE}, meters, "USD", "2027-02-01" if name == "stale-prices" else AS_OF)
    except ValueError as error:
        return dict(present=True, error=str(error))
    account = result["accounts"]["assets"]
    lines = account["meters"]
    return dict(present=True, error=None, source=account["sources"] == [SOURCE], fixed=rendered(account["fixed"]),
                retrieved=account["retrieved"].isoformat(), total=rendered(result["modeled_total"]),
                known=rendered(result["known_subtotal"]), unknown=result["unknown"], stale=result["stale"],
                units={meter: rendered(line["billable_quantity"]) for meter, line in lines.items()
                       if "billable_quantity" in line},
                costs={meter: rendered(line["cost"]) for meter, line in lines.items()})


def measure(contract):
    profiles = prices(load(ROOT / "pricing/catalog.json"))
    ordinary = quote(profiles, {"worker": "cloudflare-workers-paid"},
                     {"worker/requests": dict(unit="count", value=15000000)}, "USD", AS_OF)
    rows = {name: observe(profiles, values=FIXTURES[name], name=name) for name in contract["scenarios"] if name != "workers"}
    rows["workers"] = dict(digest=sha256(as_json(ordinary).encode()).hexdigest(), total=rendered(ordinary["modeled_total"]))
    return rows


def compare(rows, baseline, contract):
    if rows["workers"] != baseline["workers"] or rows["workers"]["total"] != "6.5":
        return False
    for name, row in rows.items():
        if name == "workers":
            continue
        if baseline[name] != {"present": False} or row["present"] is not True or row["error"] != contract["errors"].get(name):
            return False
        if row["error"] is not None:
            continue
        if not (row["source"] is True and row["fixed"] == "0" and row["retrieved"] == AS_OF
                and [row["total"], row["known"]] == contract["totals"][name]
                and row["unknown"] == contract["unknown"].get(name, [])
                and row["stale"] == (["assets"] if name == "stale-prices" else [])
                and row["units"] == contract["units"].get(name, {})
                and row["costs"] == contract["costs"][name]):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
