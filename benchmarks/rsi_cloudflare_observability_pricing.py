"""Check the account-wide Cloudflare Observability tariff that began December 2026."""

from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices
from engine.data import as_json, load
from engine.model import simulate

SUITE = "cloudflare-observability-byte-pricing"
PROTOCOL = "rsi/cloudflare-observability-pricing-protocol-v1.json"
HARNESS = "benchmarks/rsi_cloudflare_observability_pricing.py"
PROFILE = "cloudflare-observability-paid"
AS_OF = "2026-12-02"
METER_UNITS = {"logs/ingestion_gb": "GB", "logs/storage_gb_month": "GB-month"}


def workload(ingestion, storage, *, split=False, event_only=False):
    variables = {}
    terms = []
    values = {"logs/event_count": (15000000,)} if event_only else {
        "logs/ingestion_gb": (40, 35) if split else (ingestion,),
        "logs/storage_gb_month": (10, "7.5") if split else (storage,),
    }
    for meter, sources in values.items():
        for index, amount in enumerate(sources):
            name = f"origin_{len(terms)}"
            variables[name] = dict(value=amount, evidence="assumed", source="synthetic")
            terms.append(dict(meter=meter, unit=METER_UNITS.get(meter, "count"),
                              expression=name, source=f"fixture {index}"))
    return dict(version=1, workload="observability", scope="paired-account-cycle", currency="USD",
                coverage="complete", accounts={"logs": PROFILE}, terms=terms, variables=variables,
                required_meters=METER_UNITS, metrics={"events": dict(unit="count", expression="15000000")})


def fixture(name):
    a, b, date = 75, "17.5", AS_OF
    if name == "same-events-small":
        a, b = 15, "3.5"
    elif name == "storage-only":
        a, b = 45, "10.5"
    elif name == "ingestion-only":
        a, b = 75, 8
    elif name == "fractional":
        a, b = "50.1", "10.1"
    elif name == "both-at-allowance":
        a, b = 50, 10
    elif name == "missing-ingestion":
        a = None
    elif name == "before-switch":
        date = "2026-11-30"
    elif name == "expired":
        date = "2027-12-02"
    return workload(a, b, split=name == "pooled", event_only=name == "event-count-only"), date


def cost(value):
    return None if value is None else format(Decimal(value).normalize(), "f")


def measure(contract):
    catalog = load(ROOT / "pricing/catalog.json")
    profiles = prices(catalog)
    digested = {key: item for key, item in profiles.items() if key != PROFILE}
    result = {}
    for name in contract["expected"]:
        document, date = fixture(name)
        quote = None
        if PROFILE in profiles:
            priced = simulate(document, profiles, date, sensitivity=False)["scenarios"]["expected"]["pricing"]
            quote = [cost(priced["modeled_total"]), cost(priced["known_subtotal"]), priced["unknown"], priced["stale"]]
        # The historical per-event example maps 15 million events below its 20 million allowance.
        result[name] = dict(events=document["metrics"]["events"]["expression"], catalog=quote)
    result["catalog"] = dict(others=sha256(as_json(digested).encode()).hexdigest(),
                             profile=profiles.get(PROFILE), revision=catalog["revision"])
    return result


def compare(rows, baseline, contract):
    item, old = rows["catalog"], baseline["catalog"]
    profile = item["profile"]
    return (old["profile"] is None and item["others"] == old["others"]
            and item["revision"] != old["revision"] and profile["retrieved"] == AS_OF
            and profile["sources"] == contract["sources"]
            and all(rows[name]["catalog"] == expected
                    and rows[name]["events"] == baseline[name]["events"]
                    and baseline[name]["catalog"] is None for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
