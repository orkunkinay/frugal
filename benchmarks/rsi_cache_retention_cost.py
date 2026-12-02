"""Test whether lower origin volume predicts the total modeled bill."""

from fractions import Fraction
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cache_replay import replay_cache
from engine.comparison import compare_workloads

SUITE = "cache-retention-cost-inversion"
PROTOCOL = "rsi/cache-retention-cost-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_retention_cost.py"
GB = 10**9
HOUR = 3600
DATE = "2026-12-02"
METERS = {"provider/origin_gb": ("GB", "transfer / 1000000000"),
          "store/residency": ("GB-hour", "residency / 3600000000000"),
          "store/lookups": ("count", "lookups"), "store/writes": ("count", "writes")}
MISMATCH = "demand differs or is unavailable in a matched scenario"


def rate(unit, price, allowance=0):
    return dict(unit=unit, included=allowance, tiers=[dict(up_to=None, price=price)])


def fixture(name):
    requests = [[1, GB, 0, GB], [1, GB, HOUR, GB]]
    end = 4 * HOUR
    if name == "cold":
        requests[-1][0] = 2
        end = 2 * HOUR
    if name == "missing-transfer":
        requests[0][1] = None
    if name == "mixed":
        requests += [[2, GB, HOUR, GB], [2, GB, 2 * HOUR, GB]]
        end = 7 * HOUR
    trace = dict(version=1, strategy="lru", capacity_unit="bytes", capacities=[0, 2 * GB],
                 ttl_seconds=2 * HOUR, residency_end_seconds=end, requests=requests)
    billing = dict(currency="USD", fixed=0, retrieved=DATE, sources=["synthetic tariff"])
    rates = {"origin": dict(billing, meters={"origin_gb": rate("GB", 2)}),
             "storage": dict(billing, meters={
                 "residency": rate("GB-hour", 1 if name == "tie" else ".75", 3 if name == "included" else 0),
                 "lookups": rate("count", ".25" if name == "read-and-write-fees" else 0),
                 "writes": rate("count", ".50" if name == "read-and-write-fees" else 0)})}
    if name == "stale-storage":
        rates["storage"]["retrieved"] = "2025-12-02"
    return trace, rates


def model(row, requests, cleanup, *, cached):
    values = dict(requests=requests, transfer=row["origin_bytes"], residency=row["residency"][cleanup],
                  writes=row["origin_requests"] if cached else 0, lookups=requests if cached else 0)
    return dict(version=1, scope="fixture-end-to-end", workload="fixed-request-trace", currency="USD",
                coverage="complete", accounts={"provider": "origin", "store": "storage"},
                variables={name: dict(value=value, evidence="assumed", source="controlled trace replay")
                           for name, value in values.items()},
                terms=[dict(meter=meter, unit=unit, expression=expr, source="controlled trace replay")
                       for meter, (unit, expr) in METERS.items()],
                metrics={"requests": dict(unit="count", expression="requests")})


def rational(value):
    return None if value is None else str(Fraction(value))


def evaluate(name, contract):
    trace, rates = fixture(name)
    replay = replay_cache(trace)
    cold, cached = replay["capacities"]
    requests = replay["requests"]
    delayed = name in {"deferred", "included", "mixed"}
    cleanup = "request_cleanup_byte_seconds" if delayed else "eager_expiry_byte_seconds"
    baseline = model(cold, requests, cleanup, cached=False)
    candidate = model(cached, requests - (name == "mismatched-demand"), cleanup, cached=True)
    try:
        result = compare_workloads(baseline, candidate, rates, "requests", DATE)["scenarios"]["expected"]
    except ValueError as error:
        return dict(error=str(error), correct=name == "mismatched-demand" and str(error) == MISMATCH)
    origin = [cold["origin_requests"], cached["origin_requests"]]
    retained = Fraction(cached["residency"][cleanup], GB * HOUR)
    amounts = [rational(result[side]["total"]) for side in ("baseline", "candidate")]
    observed = [*origin, int(retained), *amounts]
    return dict(observed=observed, direction=result["direction"], delta=rational(result["delta"]),
                correct=retained.denominator == 1 and observed == contract["targets"][name])


def measure(contract):
    return {name: evaluate(name, contract) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    matched = [rows[key] for key in contract["comparable_with_savings"]]
    return (rows == baseline and all(row["correct"] is True for row in rows.values())
            and all(row["observed"][1] < row["observed"][0] and row["direction"] in {"same", "lower"}
                    for row in matched)
            and any(row["direction"] == "lower" for row in matched)
            and all(rows[key]["direction"] == "unknown" for key in ("missing-transfer", "stale-storage")))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
