"""Compare Cloudflare log ingestion and queryable storage over aligned days."""

from fractions import Fraction
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import read_git, run
from engine.cost import prices, quote
from engine.data import as_json, decimal_bound, decode_json

SUITE = "observability-retention-peak-replay"
PROTOCOL = "rsi/observability-retention-protocol-v1.json"
HARNESS = "benchmarks/rsi_observability_retention.py"
PRICE = "e5383b6:pricing/catalog.json"
DAY, GB = 86400, 10**9
PROFILE = "cloudflare-observability-paid"


def trace(cohorts, *, start="2026-12-01", end="2026-12-31", coverage="complete"):
    return dict(version=1, scope="illustrative-account", coverage=coverage,
                window=dict(start=start + "T00:00:00Z", end=end + "T00:00:00Z"), cohorts=cohorts)


def fixture(name):
    if name in {"early", "late", "next"}:
        start = {"early": 0, "late": 28, "next": -2}[name] * DAY
        return trace([[start, start, start + 7 * DAY, 120 * GB, 120 * GB]])
    if name == "transition":
        return trace([[-3 * DAY, -3 * DAY, 4 * DAY, 90 * GB, 90 * GB]])
    if name == "simultaneous":
        return trace([[0, 0, DAY, 90 * GB, 90 * GB], [DAY, DAY, 2 * DAY, 40 * GB, 40 * GB]])
    if name == "delayed":
        return trace([[DAY - 1, DAY, 2 * DAY, 30 * GB, 90 * GB]])
    if name == "exit-boundary":
        return trace([[30 * DAY, 30 * DAY, 31 * DAY, 60 * GB, 60 * GB]])
    if name == "uncovered":
        return trace([[DAY, DAY, 8 * DAY, 120 * GB, 120 * GB]], coverage="partial")
    if name == "thirty-one":
        return trace([[-1, -1, 31 * DAY, 60 * GB, 60 * GB]], end="2027-01-01")
    if name == "inverted":
        return trace([[0, 1, 0, 100, 200]])
    if name == "early-visibility":
        return trace([[1, 0, 2, 100, 200]])
    if name == "fractional-bytes":
        return trace([[0, 0, 1, "2.5", 200]])
    if name == "non-aligned":
        result = trace([])
        result["window"]["start"] = "2026-12-01T23:59:59Z"
        return result
    if name == "too-many":
        return trace([[0, 0, 1, 0, 0]] * 20001)
    return trace([])


def string(value):
    return None if value is None else format(value, "f")


def sample(name, convert, profiles):
    document = fixture(name)
    approximate = None
    if name in {"early", "late", "next", "transition"}:
        ingested = sum(row[-2] for row in document["cohorts"] if row[0] >= 0) // GB
        approximate = string(decimal_bound(Fraction(ingested * 7, 30), upper=True))
    if convert is None:
        return dict(steady_approximation=approximate, result=None)
    try:
        result = convert(document)
    except ValueError as error:
        return dict(steady_approximation=approximate, result=dict(error=str(error)))
    if result["coverage"] == "complete":
        meter = {"logs/ingestion_gb": dict(unit="GB", value=result["ingestion_gb"]),
                 "logs/storage_gb_month": dict(unit="GB-month", value=result["storage_gb_month"])}
        cost = quote(profiles, {"logs": PROFILE}, meter, "USD", "2026-12-02")["modeled_total"]
    else:
        cost = None
    result = dict(ingestion=string(result["ingestion_gb"]), storage=string(result["storage_gb_month"]),
                  accepted=str(result["accounted_ingested_bytes"]), stored_peak_sum=str(result["accounted_daily_peak_bytes"]),
                  floor=string(result["storage_gb_month_floor"]), ingested_floor=string(result["ingestion_gb_floor"]),
                  cost=None if cost is None else string(cost.normalize()))
    return dict(steady_approximation=approximate, result=result)


def generated(trials, convert):
    rng = Random(134356)
    matches = 0
    targets = []
    for _ in range(trials):
        horizon = 3 * 24
        cohorts = []
        for _ in range(rng.randrange(20)):
            accepted = rng.randrange(-8, horizon + 6)
            visible = accepted + rng.randrange(6)
            expiry = visible + rng.randrange(1, 14)
            cohorts.append([accepted * 3600, visible * 3600, expiry * 3600, rng.randrange(100), rng.randrange(200)])
        values = [sum(stored for _, start, stop, _, stored in cohorts if start <= hour * 3600 < stop)
                  for hour in range(horizon)]
        daily = [max(values[start:start + 24]) for start in range(0, horizon, 24)]
        ingested = sum(usage for accepted, _, _, usage, _ in cohorts if 0 <= accepted < horizon * 3600)
        targets.append([daily, ingested])
        if convert:
            report = convert(trace(cohorts, end="2026-12-04"))
            matches += (report["daily_queryable_bytes"] == daily and report["accounted_ingested_bytes"] == ingested
                        and report["storage_gb_month"] == decimal_bound(Fraction(sum(daily), 30 * GB), upper=True)
                        and report["ingestion_gb"] == decimal_bound(Fraction(ingested, GB)))
    return dict(cases=trials, matched=matches, targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from engine.observability_storage import replay_observability
    except ModuleNotFoundError as error:
        if error.name != "engine.observability_storage":
            raise
        replay_observability = None
    catalog = prices(decode_json(read_git(ROOT, "show", PRICE)))
    rows = {name: sample(name, replay_observability, catalog) for name in contract["expected"]}
    rows["seeded"] = generated(contract["trials"], replay_observability)
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name]["result"] == target and baseline[name]["result"] is None
                and rows[name]["steady_approximation"] == baseline[name]["steady_approximation"]
                for name, target in contract["expected"].items())
            and rows["early"]["steady_approximation"] == rows["late"]["steady_approximation"] == "28"
            and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
