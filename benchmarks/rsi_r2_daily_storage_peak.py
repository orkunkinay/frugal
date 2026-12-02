"""Compare R2 daily peaks with byte-time averages at the same resident usage."""

from fractions import Fraction
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import read_git, run
from engine.cost import prices, quote
from engine.data import as_json, decimal_bound, decode_json

SUITE = "r2-storage-daily-peak-accounting"
PROTOCOL = "rsi/r2-daily-storage-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_daily_storage_peak.py"
PRICE = "6a19f96e09dff6fa7dbff89ee5609d0cb1a72a6c:pricing/catalog.json"
DAY, GB = 86400, 10**9
PERIOD = 30


def trace(days, data, coverage="complete"):
    return dict(version=1, scope="fixture", days=days, coverage=coverage, readings=data)


def fixture(name):
    if name == "steady":
        return trace(30, [[0, 14 * GB]])
    if name == "burst":
        return trace(30, [[0, 0], [1800, 450 * GB], [5400, 0]])
    if name == "straddle":
        return trace(30, [[0, 0], [DAY - 1800, 450 * GB], [DAY + 1800, 0]])
    if name == "boundary":
        return trace(2, [[0, 0], [DAY, GB]])
    if name == "sampled":
        return trace(3, [[0, 3 * GB], [1, GB], [2 * DAY + 10, 6 * GB]], "sampled")
    if name == "duplicate":
        return trace(1, [[0, 0], [0, 2]])
    if name == "outside":
        return trace(1, [[0, 0], [DAY, 0]])
    if name == "missing-opening":
        return trace(1, [[1, 0]])
    if name == "fractional-bytes":
        return trace(1, [[0, "1.5"]])
    if name == "infrequent":
        return dict(trace(1, [[0, 0]]), storage_class="infrequent")
    if name == "too-many":
        return trace(1, [[second, 0] for second in range(20001)])
    return trace(1, [[0, 0]])


def resident(document):
    times = [*document["readings"], [document["days"] * DAY, 0]]
    return sum((end - start) * value for (start, value), (end, _) in pairwise(times))


def monetary(profiles, value):
    marker = {"asset/standard_storage_gb_month": dict(unit="GB-month", value=value)}
    result = quote(profiles, {"asset": "cloudflare-r2"}, marker, "USD", "2026-12-02")
    return format(result["modeled_total"].normalize(), "f")


def sample(name, convert, profiles):
    doc = fixture(name)
    legacy = None
    if doc["days"] == 30:
        legacy = monetary(profiles, decimal_bound(Fraction(resident(doc), DAY * GB * PERIOD), upper=True))
    if convert is None:
        return dict(resident_cost=legacy, result=None)
    try:
        outcome = convert(doc)
    except ValueError as error:
        return dict(resident_cost=legacy, result=dict(error=str(error)))
    def compact(value):
        return None if value is None else format(value, "f")
    exact, lower = outcome["storage_gb_month"], outcome["sampled_gb_month_floor"]
    result = dict(daily=outcome["daily_bytes"][:3], peak_sum=str(outcome["daily_bytes_sum"]),
                  storage=compact(exact), floor=compact(lower), seconds=outcome["resident_byte_seconds"],
                  price=monetary(profiles, exact) if exact is not None and doc["days"] == 30 else None)
    return dict(resident_cost=legacy, result=result)


def generated(trials, convert):
    rng = Random(5551)
    expected, matches = [], 0
    for _ in range(trials):
        horizon = 3 * 24
        updates = sorted(rng.sample(range(1, horizon), rng.randrange(15)))
        counts = {hour: rng.randrange(200) for hour in (0, *updates)}
        levels, level = [], 0
        for hour in range(horizon):
            level = counts.get(hour, level)
            levels.append(level)
        peaks = [max(levels[day * 24:(day + 1) * 24]) for day in range(3)]
        residency = sum(levels) * 3600
        expected.append([peaks, residency])
        if convert:
            values = [[hour * 3600, count] for hour, count in counts.items()]
            report = convert(trace(3, values))
            matches += (report["daily_bytes"] == peaks and report["resident_byte_seconds"] == residency
                        and report["daily_bytes_sum"] == sum(peaks)
                        and report["storage_gb_month"]
                        == decimal_bound(Fraction(sum(peaks), GB * PERIOD), upper=True))
    return dict(cases=trials, matched=matches, digest=sha256(as_json(expected).encode()).hexdigest())


def measure(contract):
    try:
        from engine.r2_storage import replay_storage
    except ModuleNotFoundError as error:
        if error.name != "engine.r2_storage":
            raise
        replay_storage = None
    profiles = prices(decode_json(read_git(ROOT, "show", PRICE)))
    rows = {name: sample(name, replay_storage, profiles) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"], replay_storage)
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name]["result"] == expected and baseline[name]["result"] is None
                and rows[name]["resident_cost"] == baseline[name]["resident_cost"]
                for name, expected in contract["expected"].items())
            and all(rows[name]["result"] == {"error": error} for name, error in contract["errors"].items())
            and rows["burst"]["resident_cost"] == rows["straddle"]["resident_cost"] == "0"
            and row["cases"] == row["matched"] == contract["trials"] and row["digest"] == old["digest"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
