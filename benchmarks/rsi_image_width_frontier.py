"""Check the responsive width frontier with and without comparable rates."""

from decimal import Decimal
from fractions import Fraction
from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_image_width_mix import cases as width_cases, delivered
from engine.data import as_json

SUITE = "unpriced-image-width-frontier"
PROTOCOL = "rsi/image-width-frontier-protocol-v1.json"
HARNESS = "benchmarks/rsi_image_width_frontier.py"
INPUTS = ("benchmarks/rsi_image_width_mix.py",)
RATE = dict(transform_usd="0.00005", transfer_usd_per_gb="0.15")


def document(case, rates=None):
    widths, assets, groups, cap = case
    data = dict(version=1, widths=list(widths),
                assets={key: {str(width): value for width, value in sizes.items()} for key, sizes in assets.items()},
                cohorts=[dict(asset=asset, requests=count, min_width=lower, max_width=upper, max_response_bytes=limit)
                         for asset, count, lower, upper, limit in groups])
    if cap is not None:
        data["max_transfer_bytes"] = cap
    if rates is not None:
        data["rates"] = rates
    return data


def cases():
    inputs = width_cases()
    cheap, popular = inputs["cheap-consolidation"], inputs["popular-small"]
    missing = document(inputs["unknown-size"])
    missing["assets"]["a"]["320"] = None
    privacy = document(popular)
    privacy["assets"]["sensitive-asset-alias"] = privacy["assets"].pop("a")
    for row in privacy["cohorts"]:
        row["asset"] = "sensitive-asset-alias"
    invalid = document(cheap)
    invalid["cohorts"][0]["requests"] = 0
    invalid_width = document(cheap)
    invalid_width["cohorts"][0]["min_width"] = 641
    return {
        "unpriced": (document(popular), popular, None),
        "priced": (document(popular, RATE), popular, RATE),
        "free-delivery": (document(popular, dict(RATE, transfer_usd_per_gb=0)), popular, dict(RATE, transfer_usd_per_gb=0)),
        "aggregate-cap": (document(inputs["transfer-cap"]), inputs["transfer-cap"], None),
        "no-safe-width": (missing, inputs["unknown-size"], None),
        "coded-size": (document(inputs["nonmonotone-measurement"]), inputs["nonmonotone-measurement"], None),
        "private-alias": (privacy, popular, None),
        "zero-count": (invalid, None, None),
        "reversed-width": (invalid_width, None, None),
        "incomplete-rates": (document(cheap, dict(transform_usd="0.00005")), None, None),
    }


def profile(row):
    return None if row is None else dict(widths=row["menu"], variants=row["variants"], transfer_bytes=row["transfer_bytes"])


def oracle(case, rates):
    if case is None:
        return "invalid"
    widths, sizes, groups, cap = case
    menus = []
    for bits in product((0, 1), repeat=len(widths)):
        subset = [width for width, present in zip(widths, bits) if present]
        if subset and (item := delivered(subset, sizes, groups, cap)) is not None:
            menus.append(profile(item))
    ordering = lambda row: (row["variants"], row["transfer_bytes"], len(row["widths"]), row["widths"])
    candidates = sorted(menus, key=ordering)
    choices = []
    for row in candidates:
        if not any(other["variants"] <= row["variants"] and other["transfer_bytes"] <= row["transfer_bytes"]
                   for other in choices):
            choices.append(row)
    selected = None
    if rates is not None and choices:
        def cost(row):
            return Fraction(rates["transform_usd"]) * row["variants"] + Fraction(rates["transfer_usd_per_gb"]) * row["transfer_bytes"] / 10**9
        winner = min(choices, key=lambda row: (cost(row), row["transfer_bytes"], row["variants"], row["widths"]))
        value = cost(winner)
        selected = dict(winner, modeled_usd=format((Decimal(value.numerator) / Decimal(value.denominator)).normalize(), "f"))
    return dict(frontier=choices, full_menu=profile(delivered(widths, sizes, groups, cap)), selected=selected,
                feasible_menus=len(menus), cases=len(groups), total_requests=sum(row[1] for row in groups),
                status="feasible" if menus else "no-known-feasible-menu", private=True)


def result(replay, payload):
    if replay is None:
        return None
    try:
        row = replay(payload)
    except ValueError:
        return "invalid"
    values = {key: row[key] for key in ("frontier", "full_menu", "selected", "feasible_menus", "cases", "total_requests", "status")}
    if values["selected"] is not None:
        selected = values["selected"]
        values["selected"] = dict(selected, modeled_usd=format(Decimal(selected["modeled_usd"]).normalize(), "f"))
    return dict(values, private="sensitive-" not in as_json(row))


def generated(trials, replay):
    rng = Random(92284)
    references = []
    exact = diverse = 0
    for _ in range(trials):
        widths = (160, 320, 640, 960, 1280)
        sizes = {"a": {width: width * rng.randrange(1, 40) for width in widths}}
        scopes = [("a", 100, 960, 1280, 128000)]
        for _ in range(rng.randrange(1, 4)):
            start = rng.randrange(0, 4)
            stop = rng.randrange(start, 5)
            scopes.append(("a", rng.randrange(1, 1000), widths[start], widths[stop], 128000))
        case = widths, sizes, scopes, rng.choice([None, 50000000, 100000000])
        rates = rng.choice([None, RATE, dict(RATE, transfer_usd_per_gb="0")])
        reference = oracle(case, rates)
        diverse += len(reference["frontier"]) > 1
        references.append(reference)
        if replay:
            exact += result(replay, document(case, rates)) == reference
    return dict(trials=trials, exact=exact, diverse=diverse, targets=sha256(as_json(references).encode()).hexdigest())


def measure(contract):
    try:
        from engine.image_widths import replay_image_widths
    except ModuleNotFoundError as error:
        if error.name != "engine.image_widths":
            raise
        replay_image_widths = None
    rows = {name: dict(oracle=oracle(case, rates), actual=result(replay_image_widths, payload))
            for name, (payload, case, rates) in cases().items()}
    rows["seeded"] = generated(contract["trials"], replay_image_widths)
    return rows


def compare(rows, baseline, contract):
    if not all(rows[name]["actual"] == rows[name]["oracle"] == baseline[name]["oracle"]
               and baseline[name]["actual"] is None for name in contract["named"]):
        return False
    before, after = baseline["seeded"], rows["seeded"]
    return (
        len(rows["unpriced"]["actual"]["frontier"]) == 2 and rows["unpriced"]["actual"]["selected"] is None
        and rows["priced"]["actual"]["selected"]["widths"] == [320, 640]
        and rows["free-delivery"]["actual"]["selected"]["widths"] == [640]
        and after["trials"] == after["exact"] == contract["trials"] == before["trials"]
        and after["targets"] == before["targets"] and after["diverse"] == before["diverse"] >= contract["minimum_diverse"]
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
