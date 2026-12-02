"""Exercise published Cloudflare Queues charges and account allowances."""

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

SUITE = "cloudflare-queues-monthly-pricing"
PROTOCOL = "rsi/cloudflare-queues-pricing-protocol-v1.json"
HARNESS = "benchmarks/rsi_cloudflare_queues_pricing.py"
PROFILE = "cloudflare-queues-paid"
DATE = "2026-12-02"
METERS = {"queue/standard_operations": "count", "queue/queues": "count", "queue/direct_egress_gb": "GB"}


def workload(operations, queues, egress, split=False):
    totals = {"queue/standard_operations": [800000, 700000] if split else [operations],
              "queue/queues": [queues], "queue/direct_egress_gb": [egress]}
    terms, inputs = [], {}
    for meter, values in totals.items():
        for value in values:
            key = f"quantity_{len(inputs)}"
            inputs[key] = dict(value=value, evidence="assumed", source="synthetic input")
            terms.append(dict(meter=meter, unit=METERS[meter], source="synthetic workload", expression=key))
    return dict(version=1, workload="matched-queues", scope="one-queue-account", coverage="complete",
                currency="USD", accounts={"queue": PROFILE},
                required_meters=METERS, variables=inputs, terms=terms)


def data(name):
    operations = {"published-small": 90000000, "published-large": 600000000,
                  "operation-edge": 1000001, "both-edge": 1000001, "unknown-queues": 1500000}.get(name, 1000000)
    queues = None if name == "unknown-queues" else 10001 if name in {"queue-edge", "both-edge"} else 10000
    date = "2027-12-02" if name == "stale" else DATE
    return workload(operations, queues, 377, name == "pooled"), date


def summarize(pricing):
    def cost(value):
        return None if value is None else format(Decimal(value).normalize(), "f")

    row = pricing["accounts"]["queue"]["meters"]
    return [cost(pricing["modeled_total"]), cost(pricing["known_subtotal"]), pricing["unknown"], pricing["stale"],
            *[cost(row[key]["allowance_remaining"]) for key in ("standard_operations", "queues")],
            cost(row["direct_egress_gb"]["cost"])]


def measure(contract):
    catalog = load(ROOT / "pricing/catalog.json")
    profiles = prices(catalog)
    rows = {}
    for name in contract["expected"]:
        document, as_of = data(name)
        rows[name] = None if PROFILE not in profiles else summarize(
            simulate(document, profiles, as_of, sensitivity=False)["scenarios"]["expected"]["pricing"])
    others = {key: value for key, value in profiles.items() if key != PROFILE}
    rows["catalog"] = dict(profile=profiles.get(PROFILE), revision=catalog["revision"],
                           others=sha256(as_json(others).encode()).hexdigest())
    return rows


def compare(rows, baseline, contract):
    entry, previous = rows["catalog"], baseline["catalog"]
    return (all(rows[name] == expected and baseline[name] is None for name, expected in contract["expected"].items())
            and previous["profile"] is None and entry["others"] == previous["others"]
            and entry["revision"] != previous["revision"] and entry["profile"]["retrieved"] == DATE
            and entry["profile"]["sources"] == contract["sources"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
