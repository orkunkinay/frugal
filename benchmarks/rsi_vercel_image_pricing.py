"""Validate Vercel image meters and the existing monthly Pro credit pool."""

from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices, quote
from engine.data import as_json, load

SUITE = "vercel-image-optimization-tariff"
PROTOCOL = "rsi/vercel-image-pricing-protocol-v1.json"
HARNESS = "benchmarks/rsi_vercel_image_pricing.py"
DATE = "2026-12-03"
HOBBY = "vercel-hobby"
PRO = "vercel-pro-iad1"
METERS = {"image_transformations": "count", "image_cache_reads": "unit", "image_cache_writes": "unit"}


def cases(name):
    if name.startswith("hobby-"):
        trans, reads, writes = (5000, 300000, 100000)
        if name == "hobby-transform-over":
            trans += 1
        if name == "hobby-read-over":
            reads += 1
        if name == "hobby-write-over":
            writes += 1
        if name == "hobby-missing":
            reads = None
        return HOBBY, (trans, reads, writes), 0, DATE
    if name == "pro-zero":
        return PRO, (0, 0, 0), 0, DATE
    if name == "pro-covered":
        return PRO, (100000, 1000000, 1000000), 100, DATE
    if name == "pro-missing":
        return PRO, (100000, 1000000, None), 300, DATE
    date = {"pro-future": "2026-11-30", "pro-expired": "2027-12-03"}.get(name, DATE)
    return PRO, (100000, 1000000, 1000000), 300, date


def shown(value):
    return None if value is None else format(Decimal(value).normalize(), "f")


def sample(name, profiles):
    profile, quantities, origin, date = cases(name)
    usage = {"web/origin_gb": {"value": origin, "unit": "GB"}}
    usage.update({f"web/{meter}": dict(value=amount, unit=unit)
                  for (meter, unit), amount in zip(METERS.items(), quantities, strict=True)})
    report = quote(profiles, {"web": profile}, usage, "USD", date)
    item = report["accounts"]["web"]
    return [shown(report["modeled_total"]), shown(report["known_subtotal"]), shown(item["credit_applied"]),
            report["unknown"], report["stale"], [shown(item["meters"][key]["cost"]) for key in METERS],
            [shown(item["meters"][key]["allowance_remaining"]) for key in METERS]]


def metadata(profile):
    removed = set(METERS)
    original = dict(profile, meters={key: value for key, value in profile["meters"].items() if key not in removed})
    del original["retrieved"], original["sources"]
    return dict(prior_rates=sha256(as_json(original).encode()).hexdigest(),
                available=sorted(removed & profile["meters"].keys()),
                retrieved=profile["retrieved"], sources=list(profile["sources"]))


def measure(contract):
    catalog = load(ROOT / "pricing/catalog.json")
    profiles = prices(catalog)
    rows = {key: sample(key, profiles) for key in contract["expected"]}
    rows["catalog"] = dict(revision=catalog["revision"], hobby=metadata(profiles[HOBBY]), pro=metadata(profiles[PRO]))
    return rows


def compare(rows, baseline, contract):
    current, previous = rows["catalog"], baseline["catalog"]
    return (
        all(rows[key] == result for key, result in contract["expected"].items())
        and all(baseline[key][0] is None and set(baseline[key][3]) == {f"web/{meter}" for meter in METERS}
                for key in contract["expected"])
        and current["revision"] != previous["revision"]
        and all(not previous[plan]["available"] and current[plan]["available"] == sorted(METERS)
                and current[plan]["prior_rates"] == previous[plan]["prior_rates"]
                and current[plan]["retrieved"] == DATE
                and current[plan]["sources"] == [*previous[plan]["sources"], *contract["sources"][plan]]
                for plan in ("hobby", "pro"))
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
