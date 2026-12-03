"""Reproduce the provider's published Durable Object compute pricing examples."""

from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices, quote
from engine.data import as_json, load

SUITE = "durable-object-compute-tariff"
PROTOCOL = "rsi/durable-object-compute-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_object_tariff.py"
PROFILE = "cloudflare-durable-objects-paid"
WORKERS = "cloudflare-workers-paid"
DATE = "2026-12-03"


def used(requests, duration):
    return {"objects/requests": dict(unit="count", value=requests),
            "objects/duration_gb_s": dict(unit="GB-s", value=duration)}


def formatted(value):
    return None if value is None else format(value.normalize(), "f")


def report(result):
    meters = result["accounts"]["objects"]["meters"]
    blocks = [formatted(meters[key].get("billable_quantity")) for key in ("requests", "duration_gb_s")]
    return dict(total=formatted(result["modeled_total"]), subtotal=formatted(result["known_subtotal"]),
                blocks=blocks, unknown=result["unknown"], stale=result["stale"])


def measure(contract):
    catalog = load(ROOT / "pricing/catalog.json")
    profiles = prices(catalog)
    prior = {key: value for key, value in profiles.items() if key != PROFILE}
    rows = {"prior-catalog": sha256(as_json(prior).encode()).hexdigest()}
    if PROFILE not in profiles:
        return dict(rows, **dict.fromkeys(set(contract["scenarios"]) - rows.keys()))
    info = profiles[PROFILE]
    rows["source"] = dict(source_urls=info["sources"], retrieved=info["retrieved"], revision=catalog["revision"])
    author_cases = {"http-example": (1500000, 128000), "socket-example": (3750000, 11059200),
                    "scaled-example": (12960100, 33177600), "hibernating-example": (21610000, 552960)}
    for name, (requests, duration) in author_cases.items():
        usage = dict(used(requests, duration), **{"worker/requests": dict(unit="count", value=0),
                                                 "worker/cpu_ms": dict(unit="ms", value=0)})
        rows[name] = report(quote(profiles, {"objects": PROFILE, "worker": WORKERS}, usage, "USD", DATE))
    objects = {"objects": PROFILE}
    rows["allowance"] = report(quote(profiles, objects, used(1000000, 400000), "USD", DATE))
    rows["first-overage"] = report(quote(profiles, objects, used(1000001, "400000.001"), "USD", DATE))
    rows["unknown-duration"] = report(quote(profiles, objects, used(1000001, None), "USD", DATE))
    rows["stale"] = report(quote(profiles, objects, used(1000000, 400000), "USD", "2027-03-01"))
    wrong = used(1000000, 400000)
    wrong["objects/duration_gb_s"]["unit"] = "ms"
    try:
        rows["bad-unit"] = report(quote(profiles, objects, wrong, "USD", DATE))
    except ValueError:
        rows["bad-unit"] = "invalid"
    return rows


def compare(rows, reference, contract):
    return (rows["prior-catalog"] == reference["prior-catalog"]
            and all(rows[name] == expected and reference[name] is None for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
