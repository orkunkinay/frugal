"""Compare billed forecast thresholds with independent rational usage arithmetic."""

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine.measurement import forecast

SUITE = "rounded-forecast-billing-precision"
PROTOCOL = "rsi/rounded-forecast-protocol-v1.json"
HARNESS = "benchmarks/rsi_rounded_forecast_precision.py"
START = date(2026, 12, 1)
AS_OF = START.isoformat()
METER = "account/storage"


def day(offset):
    return (START + timedelta(days=offset)).isoformat()


def make(current, cutoff, end, headroom, allowance, increment=1, event=None, *, rounded=True):
    rate = dict(unit="units", included=allowance, tiers=[dict(up_to=None, price=2, per=increment)])
    if rounded:
        rate["billing_increment"] = increment
    profiles = {"test": dict(currency="USD", fixed=0, meters={"storage": rate}, sources=["Synthetic price"],
                             retrieved=AS_OF)}
    reading = dict(unit="units", value=current)
    series = dict(version=1, scope="precision-control", source="synthetic usage", start=day(0), end=day(end),
                  points=[dict(through=day(cutoff), usage={METER: reading})],
                  accounts={"account": "test"}, billable_meters={METER: "units"}, coverage="complete",
                  currency="USD", budget=1, headroom_at=day(headroom), headroom_cost=True)
    if event:
        start, stop, daily = event
        series["events"] = [dict(meter=METER, unit="units", start=day(start), end=day(stop),
                                  rate_per_day=daily, source="Synthetic event")]
    return series, profiles


def fixture(name):
    if name == "terminal":
        return make("10.000000000000000000000001", 1, 1, 1, 10)
    if name == "reported":
        return make("10.000000000000000000000001", 1, 2, 1, 10)
    if name == "future":
        return make("1e-24", 1, 4, 3, "3e-24")
    if name == "recurring-rate":
        return make(2, 3, 6, 4, 4)
    if name == "below-boundary":
        return make("1e-30", 3, 5, 5, "2e-30")
    if name == "past-boundary":
        return make("1e-30", 3, 7, 6, "2e-30")
    if name == "event":
        return make(0, 1, 4, 3, "1e-24", event=(1, 3, "1e-24"))
    if name == "replacement":
        return make(2, 3, 6, 6, "3.5", event=(3, 4, 0))
    return make(2, 3, 6, 6, "3.5", event=(3, 4, 0), rounded=False)


def compact(value):
    return None if value is None else format(value.normalize(), "f")


def summarize(report):
    price = report["pricing"]["expected"]["modeled_total"]
    headroom = report["headroom"]["cost"]
    conditional = report.get("conditional")
    return [compact(price), report["budget"]["status"]["expected"],
            report["budget"]["days_to_limit"]["expected"], compact(headroom["at_reported_usage"]["total"]),
            compact(headroom["cases"]["expected"]["total"]),
            None if conditional is None else compact(conditional["pricing"]["modeled_total"]),
            None if conditional is None else compact(headroom["conditional"]["total"])]


def generated(cases):
    rng = Random(9561)
    exact, targets = 0, []
    for _ in range(cases):
        current = Decimal(rng.randrange(20)).scaleb(-23)
        allowance = Decimal(rng.randrange(30)).scaleb(-23)
        increment = Decimal(rng.randrange(1, 8)).scaleb(-23)
        cutoff = rng.randrange(1, 5)
        end = cutoff + rng.randrange(8)
        headroom = rng.randint(cutoff, end)
        series, profiles = make(current, cutoff, end, headroom, allowance, increment)
        observed = summarize(forecast(series, profiles, AS_OF))
        rate = Fraction(current) / cutoff
        anchored, block = Fraction(allowance), Fraction(increment)

        def billed(offset):
            return 2 * ceil(max(0, rate * offset - anchored) / block)

        days = [offset for offset in range(cutoff, end + 1) if billed(offset) > 0]
        target = [str(billed(end)), "reaches_limit" if days else "beyond_cycle", days[0] - cutoff if days else None,
                  str(billed(cutoff)), str(billed(headroom)), None, None]
        targets.append(target)
        exact += observed == target
    return dict(cases=cases, matched=exact, targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        if name == "seeded":
            rows[name] = generated(contract["trials"])
        else:
            series, profiles = fixture(name)
            result = forecast(series, profiles, AS_OF)
            rows[name] = dict(outcome=summarize(result), digest=sha256(as_json(result).encode()).hexdigest())
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name]["outcome"] == expected for name, expected in contract["expected"].items())
            and rows["unrounded"] == baseline["unrounded"]
            and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"]
            and row["matched"] - old["matched"] >= contract["minimum_fixes"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
