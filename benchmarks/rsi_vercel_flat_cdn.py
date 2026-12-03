"""Check Flat Rate CDN capacity across request and transfer ranges."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, load

SUITE = "vercel-flat-cdn-capacity"
PROTOCOL = "rsi/vercel-flat-cdn-protocol-v1.json"
HARNESS = "benchmarks/rsi_vercel_flat_cdn.py"
DATE = "2026-12-03"
TIERS = (("included", 1_000_000, 1000, 0), ("10m", 10_000_000, 50_000, 20),
         ("50m", 50_000_000, 50_000, 100), ("150m", 150_000_000, 50_000, 300))


def workload(requests, transfer, current="included", eligibility="confirmed"):
    return dict(version=1, scope="sample-vercel-team", eligibility=eligibility, current_tier=current,
                usage=dict(requests=requests, transfer_gb=transfer))


def cases():
    return {
        "included": workload(1_000_000, 1000),
        "requests-drive-up": workload(10_000_001, 20, "10m"),
        "bytes-drive-up": workload(2000, 1001),
        "bytes-outside": workload(100, 50_001, "150m"),
        "requests-outside": workload(150_000_001, 50_000, "150m"),
        "uncertain-bounded": workload(dict(low=3_000_000, high=25_000_000), dict(low=800, high=2000), "10m"),
        "transfer-unavailable": workload(800_000, None),
        "lower-outside": workload(None, dict(low=50_001, high=None)),
        "eligibility-unknown": workload(50000, 1300, eligibility="unknown"),
        "excluded": workload(50000, 1300, eligibility="excluded"),
        "stale": workload(50000, 1300),
        "invalid-reversed": workload(dict(low=2, high=1), None),
        "invalid-fractional-count": workload("1.25", 10),
    }


def summary(report):
    tiers = report["tiers"]
    return [report["eligibility"], report["fresh"], [row["fit"] for row in tiers],
            report["first_possible_tier"], report["first_certain_tier"], report["current_fit"],
            report["possible_outside_tiers"], report["provider_transition"],
            [row["monthly_addon_usd"] for row in tiers]]


def select(requests, transfer):
    return next((key for key, limit, gb, _ in TIERS if requests <= limit and transfer <= gb), None)


def oracle(left, right):
    low, high = list(zip(*((value["low"], value["high"]) if isinstance(value, dict)
                          else (0, None) if value is None else (value, value) for value in (left, right))))
    best = select(*low)
    worst = select(*(value if value is not None else 10**12 for value in high))
    return best, worst, worst is None


def baseline_requests(requests):
    if isinstance(requests, dict):
        requests = requests["low"]
    return select(requests or 0, 0)


def generated(count, assess, tariff):
    rng = Random(887527)
    results = []
    matched = missed_by_request_only = 0
    for _ in range(count):
        requests = rng.choice([0, 300000, 1000000, 1000001, 9999999, 30000000, 150000000, 160000000])
        transfer = rng.choice([0, 999, 1000, 1001, 20000, 50000, 50001, 90000])
        current = rng.choice([tier[0] for tier in TIERS] + [None])
        if rng.randrange(3) == 0:
            requests = dict(low=requests, high=None if rng.randrange(2) else requests + rng.randrange(10000000))
        if rng.randrange(2) == 0:
            transfer = dict(low=transfer, high=None if rng.randrange(3) == 0 else transfer + rng.randrange(20000))
        expected = oracle(requests, transfer)
        results.append(expected)
        missed_by_request_only += expected[0] != baseline_requests(requests) or expected[0] != expected[1]
        if assess is not None:
            result = assess(workload(requests, transfer, current), tariff, DATE)
            matched += expected == (result["first_possible_tier"], result["first_certain_tier"], result["possible_outside_tiers"])
    return dict(cases=count, matched=matched, request_only_misses=missed_by_request_only,
                reference_digest=sha256(as_json(results).encode()).hexdigest())


def measure(contract):
    try:
        from engine.vercel_flat_cdn import assess_capacity
    except ModuleNotFoundError as error:
        if error.name != "engine.vercel_flat_cdn":
            raise
        assess_capacity = None
    tariff_path = ROOT / "pricing/vercel-flat-cdn.json"
    tariff = load(tariff_path) if tariff_path.is_file() else None
    rows = {}
    for name, document in cases().items():
        requests = document["usage"]["requests"]
        prior = baseline_requests(0 if name == "invalid-fractional-count" else requests)
        checked = None
        if assess_capacity is not None:
            try:
                checked = summary(assess_capacity(document, tariff, "2027-12-03" if name == "stale" else DATE))
            except ValueError:
                checked = "invalid"
        rows[name] = dict(requests_only=prior, assessed=checked)
    rows["seeded"] = generated(contract["trials"], assess_capacity, tariff)
    rows["sources"] = None if not tariff else [tariff["revision"], tariff["retrieved"], tariff["valid_days"], tariff["source"]]
    return rows


def compare(rows, before, contract):
    if not all(rows[name] == dict(requests_only=before[name]["requests_only"], assessed=expected)
               and before[name]["assessed"] is None for name, expected in contract["expected"].items()):
        return False
    seed, old = rows["seeded"], before["seeded"]
    return (
        rows["sources"] == contract["sources"] and before["sources"] is None
        and seed["cases"] == seed["matched"] == contract["trials"] == old["cases"]
        and seed["reference_digest"] == old["reference_digest"]
        and seed["request_only_misses"] == old["request_only_misses"] >= contract["minimum_misses"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
