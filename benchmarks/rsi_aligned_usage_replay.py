"""Evaluate complete historical workload mixes against independent tariff arithmetic."""

from datetime import date, timedelta
from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from math import ceil
from pathlib import Path
from random import Random
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import measurement
from engine.data import as_json

SUITE = "aligned-usage-replay"
PROTOCOL = "rsi/aligned-usage-replay-protocol-v1.json"
HARNESS = "benchmarks/rsi_aligned_usage_replay.py"
START = date(2026, 12, 1)
KEYS = ("one/compute", "two/transfer")
METER_NAMES = ("compute", "transfer")
STANDARD = ((0, 1, 2, 0), (0, 1, 1, 0))


def day(offset):
    return (START + timedelta(days=offset)).isoformat()


def document(windows, tariffs=STANDARD, future=5, shared=False):
    total, elapsed, points = [0, 0], 1, []
    for duration, compute, transfer in [(0, 0, 0), *windows]:
        total[0] += compute
        total[1] += transfer
        elapsed += duration
        keys = ("one/compute", "one/transfer") if shared else KEYS
        usage = {key: dict(unit="units", value=value) for key, value in zip(keys, total)}
        points.append(dict(through=day(elapsed), usage=usage))
    accounts = ("one", "one") if shared else ("one", "two")
    profiles = {}
    for account, name, (included, block, price, credit) in zip(accounts, METER_NAMES, tariffs):
        profile = profiles.setdefault(account, dict(currency="USD", fixed=0, credit=credit,
                                      sources=["Synthetic tariff"], retrieved=day(0), meters={}))
        profile["meters"][name] = dict(unit="units", included=included, billing_increment=block,
                                       credit_eligible=True, tiers=[dict(up_to=None, price=price, per=block)])
    series = dict(version=1, scope="synthetic account cohort", source="synthetic counters", start=day(0),
                  end=day(elapsed + future), points=points, accounts={key: key for key in accounts},
                  billable_meters=dict.fromkeys(keys, "units"), coverage="complete", currency="USD", budget=200,
                  aligned_replay=True)
    return series, profiles


def fixture(name):
    windows = [(1, 10, 0), (1, 0, 20), (1, 10, 0)]
    tariffs, future = STANDARD, 5
    if name == "surge":
        windows = [(1, 10, 20), (1, 0, 0), (1, 10, 20)]
    if name == "sparse":
        windows = windows[:1]
    if name == "repeat":
        windows = [(1, 4, 6)] * 12
    if name == "irregular-credit":
        windows, tariffs = [(3, 1, 5), (2, 1, 2), (1, 0, 1)], ((1, 3, 5, 6), (2, 2, 4, 6))
    if name == "terminal":
        future = 0
    series, profiles = document(windows, tariffs, future, shared=name == "irregular-credit")
    if name == "scope":
        series["coverage"] = "partial"
    elif name == "unpriced":
        profiles["two"]["meters"] = {}
    elif name == "stale":
        profiles["one"]["retrieved"] = "2026-01-01"
    elif name == "no-profiles":
        profiles = None
    elif name == "provisional":
        series["points"][1]["complete"] = False
    elif name == "latest-provisional":
        series["points"].append(dict(through=day(5), complete=False, usage={}))
    elif name == "missing-interior":
        series["points"][1]["usage"].pop(KEYS[0])
    elif name == "missing-cutoff":
        series["points"][-1]["usage"][KEYS[1]]["value"] = None
    elif name == "event":
        series["events"] = [dict(meter=KEYS[0], unit="units", start=day(4), end=day(6),
                                  rate_per_day=15, source="synthetic event")]
    elif name == "invalid-flag":
        series["aligned_replay"] = "yes"
    return series, profiles, windows, tariffs, future


def price_window(current, window, tariffs, future, shared):
    duration, *delta = window
    charges = []
    for value, change, (included, block, price, _) in zip(current, delta, tariffs):
        amount = value + Fraction(change * future, duration)
        charges.append(price * ceil(max(0, amount - included) / block))
    if shared:
        return max(0, sum(charges) - tariffs[0][3])
    return sum(max(0, charge - tariff[3]) for charge, tariff in zip(charges, tariffs))


def targets(windows, tariffs, future, shared=False):
    current = [sum(window[position] for window in windows) for position in (1, 2)]
    dates, through = [], 1
    for duration, *_ in windows:
        dates.append((day(through), day(through + duration)))
        through += duration
    return [[start, end, str(price_window(current, window, tariffs, future, shared))]
            for (start, end), window in zip(dates[-7:], windows[-7:])]


def compact(value):
    return None if value is None else format(Decimal(value).normalize(), "f")


def summarize(series, profiles):
    with patch.object(measurement, "quote", wraps=measurement.quote) as quote:
        try:
            output = measurement.forecast(series, profiles, day(0))
        except ValueError:
            return dict(status="invalid")
    replay = output.pop("aligned_replay", None)
    result = dict(ordinary=sha256(as_json(output).encode()).hexdigest(), calls=quote.call_count,
                  ordinary_high=compact(output["pricing"].get("high", {}).get("modeled_total")),
                  ordinary_budget=output["budget"]["status"]["high"] if output["budget"] else None)
    if replay:
        result["status"] = replay["status"]
        result["windows"] = [[window["start"].isoformat(), window["end"].isoformat(),
                              compact(window["modeled_total"])] for window in replay["windows"]]
        result["range"] = [compact(replay["modeled_range"][key]) for key in ("low", "high")] if replay["modeled_range"] else None
        result["kind"] = replay["kind"]
    return result


def generated(trials):
    rng = Random(1752)
    claims, matched, ordinary_calls = [], 0, 0
    for index in range(trials):
        windows = [(rng.randint(1, 5), rng.randrange(25), rng.randrange(25))
                   for _ in range(rng.randint(2, 11))]
        credit = rng.randint(0, 19)
        tariffs = tuple((rng.randint(0, 50), rng.randint(1, 9), rng.randint(1, 9), credit) for _ in KEYS)
        future = rng.randint(1, 19)
        shared = bool(index % 2)
        target = targets(windows, tariffs, future, shared)
        claims.append(target)
        series, profiles = document(windows, tariffs, future, shared)
        observed = summarize(series, profiles)
        series["aligned_replay"] = False
        ordinary = summarize(series, profiles)
        costs = [int(row[-1]) for row in target]
        matched += (observed.get("status") == "modeled" and observed.get("windows") == target
                    and observed.get("kind") == "historical-rate-scenarios"
                    and observed["range"] == [str(min(costs)), str(max(costs))]
                    and observed["ordinary"] == ordinary["ordinary"]
                    and 0 <= observed["calls"] - ordinary["calls"] <= 7)
        ordinary_calls += ordinary["calls"]
    return dict(cases=trials, matched=matched, ordinary_calls=ordinary_calls,
                targets=sha256(as_json(claims).encode()).hexdigest())


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        if name == "seeded":
            rows[name] = generated(contract["trials"])
        else:
            series, profiles, windows, tariffs, future = fixture(name)
            row = summarize(series, profiles)
            if name in {"substitution", "surge", "repeat", "irregular-credit", "event"}:
                row["target"] = targets(windows, tariffs, future, name == "irregular-credit")
            if name == "substitution":
                total = [sum(window[position] for window in windows) for position in (1, 2)]
                row["unseen_mix"] = str(price_window(total, (1, 10, 20), tariffs, future, False))
            rows[name] = row
    return rows


def compare(rows, baseline, contract):
    seed, old_seed = rows["seeded"], baseline["seeded"]
    if (seed["cases"] != seed["matched"] or seed["cases"] != contract["trials"]
            or old_seed["matched"] != 0 or any(seed[key] != old_seed[key] for key in ("targets", "ordinary_calls"))):
        return False
    for name, expected in contract["statuses"].items():
        row, old = rows[name], baseline[name]
        if row.get("status") != expected:
            return False
        if expected == "invalid":
            if "ordinary" not in old:
                return False
            continue
        if row.get("kind") != "historical-rate-scenarios" or row["ordinary"] != old["ordinary"]:
            return False
        if expected != "modeled" and (row["windows"] or row["range"] is not None or row["calls"] != old["calls"]):
            return False
        if name in {"substitution", "surge", "repeat", "irregular-credit", "event"} and row["windows"] != old["target"]:
            return False
    return (all(all(rows[name].get(key) == value for key, value in expected.items())
                for name, expected in contract["expected"].items())
            and rows["repeat"]["calls"] == baseline["repeat"]["calls"]
            and len(rows["latest-provisional"]["windows"]) == 3)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
