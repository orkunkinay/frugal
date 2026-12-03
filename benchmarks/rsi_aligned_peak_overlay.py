"""Check time-aligned common and incremental peaks against exhaustive trajectories."""

from datetime import date, timedelta
from functools import cache
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import quote
from engine.data import as_json

SUITE = "bound-aligned-peak-overlays"
PROTOCOL = "rsi/peak-overlay-protocol-v1.json"
HARNESS = "benchmarks/rsi_aligned_peak_overlay.py"


def day(position):
    return (date(2026, 11, 1) + timedelta(days=position)).isoformat() + "T00:00:00Z"


def document(groups):
    return dict(version=1, scope="synthetic-overlay", unit="count", coverage="complete",
                window=dict(start=day(0), end=day(max(map(len, groups)))),
                scopes={f"PRIVATE_PROJECT_STUB_{index}": [dict(through=day(day_index), common=common, added=added)
                                                         for day_index, (common, added) in enumerate(windows, 1)]
                        for index, windows in enumerate(groups)})


def fixture(name):
    frame = [([0,450], [0,30]), ([30,50], [0,450])]
    if name == "coincident":
        frame = [([0,450], [0,450])]
    if name == "floor":
        frame = [([450,500], [51,60])]
    if name == "fractional":
        frame = [(["0.25","0.75"], ["0.30","0.55"])]
    if name == "zero":
        frame = [([0,0],[0,0])]
    if name == "unknown":
        frame = [([0,450], [0,30]), ([30,50], None)]
    if name == "unknown-common":
        frame = [(None, [0,60]), ([30,50], [0,400])]
    if name == "both-unknown":
        frame = [(None,None)]
    if name == "constant":
        frame = [([450,450],[20,20])]
    if name == "inverted":
        frame = [([4,2],[0,30])]
    extra = [[([100,120],[20,30]), ([0,4],[3,8])]] if name == "two-projects" else []
    data = document([frame, *extra])
    if name == "partial":
        data["coverage"] = "partial"
    if name == "truncated":
        data["window"]["end"] = day(3)
    if name == "duplicate-date":
        data["scopes"]["PRIVATE_PROJECT_STUB_0"][1]["through"] = day(1)
    if name == "out-of-cycle":
        data["scopes"]["PRIVATE_PROJECT_STUB_0"][1]["through"] = day(3)
    return data


@cache
def sequences(low, high):
    return [values for values in product(range(low, high + 1), repeat=3)
            if min(values) == low and max(values) == high]


@cache
def exhaustive(common, added):
    possible = {max(sum(pair) for pair in zip(first, second, strict=True))
                for first in sequences(*common) for second in sequences(*added)}
    return min(possible), max(possible)


def expected(groups):
    original = sum(max(first[1] for first, _ in scope) for scope in groups)
    naive = sum(max(first[1] for first, _ in scope) + max(second[1] for _, second in scope) for scope in groups)
    ranges = [[exhaustive(common, added) for common, added in scope] for scope in groups]
    lower, upper = (sum(max(frame[i] for frame in scope) for scope in ranges) for i in (0, 1))
    return dict(baseline=[str(original),str(original)], combined=[str(lower),str(upper)],
                added=[str(lower-original),str(upper-original)], unpaired=str(naive), private=False)


def evaluate(data):
    try:
        from engine.peak_overlay import bound_peak_overlay
    except ModuleNotFoundError as error:
        if error.name != "engine.peak_overlay":
            raise
        return None
    try:
        result = bound_peak_overlay(data)
    except ValueError:
        return dict(invalid=True)
    def bound(key):
        interval = result[key]
        return None if interval is None else [None if interval[name] is None else format(interval[name], "f")
                                              for name in ("low", "high")]
    return dict(baseline=bound("baseline_peak"), combined=bound("combined_peak"), added=bound("increase"),
                unpaired=None if result["unpaired_high"] is None else format(result["unpaired_high"], "f"),
                private="PRIVATE_PROJECT_STUB" in as_json(result))


def generated(trials):
    rng = Random(7849)
    match, narrowed, ideal = 0, 0, []
    for _ in range(trials):
        buckets = rng.randint(1,4)
        groups = [[tuple(tuple(sorted((rng.randint(0,3),rng.randint(0,3)))) for _ in range(2))
                   for _ in range(buckets)] for _ in range(rng.randint(1,3))]
        answer = expected(groups)
        narrowed += int(answer["combined"][1]) < int(answer["unpaired"])
        match += evaluate(document(groups)) == answer
        ideal.append(answer)
    return dict(cases=trials, matched=match, narrowed=narrowed, oracle=sha256(as_json(ideal).encode()).hexdigest())


def overage(result, as_of):
    if not result:
        return None
    profiles = json.loads((ROOT / "pricing/catalog.json").read_text())["profiles"]
    key = "account/realtime_peak_connections"
    values=[]
    for amount in (result["combined"][1], result["unpaired"]):
        bill = quote(profiles, {"account":"supabase-realtime-pro-overages"}, {key:dict(unit="count",value=amount)}, "USD", as_of)
        values.append(format(bill["modeled_total"].normalize(), "f"))
    return values


def measure(contract):
    rows={}
    for name in contract["scenarios"]:
        if name=="seeded":
            rows[name]=generated(contract["trials"])
        else:
            actual=evaluate(fixture(name))
            rows[name]=dict(result=actual, fees=overage(actual, contract["as_of"]) if name=="distinct-windows" else None)
    return rows


def compare(rows, prior, contract):
    seed, old=rows["seeded"],prior["seeded"]
    return (seed["matched"] == seed["cases"] == contract["trials"] and old["matched"] == 0
            and dict(seed,matched=0)==old and seed["narrowed"] >= contract["minimum_narrowed"]
            and rows["distinct-windows"]["fees"]==["0","10"] and prior["distinct-windows"]["fees"] is None
            and all(rows[name]["result"]==result and prior[name]["result"] is None for name,result in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
