"""Evaluate responsive image size consolidation against delivered bytes and cache work."""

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
from engine.data import as_json

SUITE = "matched-image-width-economics"
PROTOCOL = "rsi/image-width-mix-protocol-v1.json"
HARNESS = "benchmarks/rsi_image_width_mix.py"
PER_TRANSFORM = Fraction(".00005")
PER_BYTE = Fraction(".15") / 10**9
WIDTHS = (320, 640, 960, 1280)


def delivered(menu, sizes, groups, cap=None):
    out = []
    required = set()
    byte_count = 0
    for asset, requests, lower, upper, limit in groups:
        choices = [width for width in menu if lower <= width <= upper and width in sizes[asset]
                   and sizes[asset][width] <= limit]
        if not choices:
            return None
        width = min(choices)
        required.add((asset, width))
        byte_count += sizes[asset][width] * requests
        out.append(width)
    if cap is not None and byte_count > cap:
        return None
    charge = PER_TRANSFORM * len(required) + PER_BYTE * byte_count
    return dict(menu=list(menu), variants=len(required), transfer_bytes=byte_count, choices=out, charge=charge)


def oracle(widths, sizes, groups, cap):
    profiles = []
    for flags in product((False, True), repeat=len(widths)):
        menu = tuple(width for width, present in zip(widths, flags) if present)
        if menu and (profile := delivered(menu, sizes, groups, cap)) is not None:
            profiles.append(profile)
    if not profiles:
        return None, None
    def key(row, *, price):
        priority = row["charge"] if price else row["variants"]
        return priority, row["transfer_bytes"], row["variants"], len(row["menu"]), row["menu"]
    return min(profiles, key=lambda row: key(row, price=True)), min(profiles, key=lambda row: key(row, price=False))


def serialized(row):
    if row is None:
        return None
    cost = row["charge"]
    return dict(row, charge=format((Decimal(cost.numerator) / Decimal(cost.denominator)).normalize(), "f"))


def cases():
    return {
        "cheap-consolidation": ((320, 640), {"a": {320: 1024, 640: 1200}},
                                [("a", 1, 320, 640, 1500), ("a", 1, 640, 640, 1500)], None),
        "popular-small": ((320, 640), {"a": {320: 2000, 640: 200000}},
                          [("a", 10000, 320, 640, 250000), ("a", 10, 640, 640, 250000)], None),
        "width-contract": ((320, 640), {"a": {320: 1024, 640: 1200}},
                           [("a", 1, 320, 320, 1500), ("a", 1, 640, 640, 1500)], None),
        "transfer-cap": ((320, 640), {"a": {320: 1024, 640: 1200}},
                         [("a", 1, 320, 640, 1500), ("a", 1, 640, 640, 1500)], 2300),
        "nonmonotone-measurement": ((320, 640), {"a": {320: 5000, 640: 4800}},
                                    [("a", 30, 320, 640, 5200), ("a", 2, 640, 640, 5200)], None),
        "unknown-size": ((320, 640), {"a": {640: 4800}}, [("a", 1, 320, 320, 5200)], None),
        "per-response-cap": ((320, 640), {"a": {320: 1024, 640: 1200}},
                             [("a", 2, 320, 640, 1100), ("a", 1, 640, 640, 1500)], None),
        "shared-variant": ((320, 640, 960), {"a": {320: 1024, 640: 2400, 960: 2700}},
                           [("a", 20, 320, 960, 3000), ("a", 5, 640, 960, 3000), ("a", 1, 960, 960, 3000)], None),
    }


def sample(case, choose):
    widths, sizes, groups, cap = case
    full = delivered(*case)
    reference, minimum = oracle(*case)
    result = choose(widths, sizes, groups, cap, PER_TRANSFORM, PER_BYTE) if choose else None
    return dict(full=serialized(full), target=serialized(reference), transform_only=serialized(minimum), candidate=serialized(result))


def generated(count, choose, *, feasible=False):
    rng = Random(33311 if feasible else 33284)
    matches = beneficial = reversal = unknown = 0
    reports = []
    for _ in range(count):
        assets = ("one", "two")
        sizes = {asset: {width: rng.randrange(1000, 100000) for width in WIDTHS}
                 for asset in assets}
        groups = []
        for _ in range(rng.randrange(2, 12)):
            asset = rng.choice(assets)
            start = rng.randrange(len(WIDTHS))
            end = rng.randrange(start, len(WIDTHS))
            groups.append((asset, rng.choice((1, 4, 20, 300, 8000)), WIDTHS[start], WIDTHS[end],
                           rng.choice((25000, 100000, 100000))))
        if feasible:
            base = rng.randrange(1000, 4000)
            medium = base + rng.randrange(100, 25000)
            large = medium + rng.randrange(100, 85000)
            sizes = {"one": {320: base, 640: medium, 960: large, 1280: large + 10000}}
            groups = [("one", rng.choice((1, 5, 500, 30000)), 320, 960, large),
                      ("one", rng.choice((1, 20, 4000)), 640, 960, large),
                      ("one", rng.randrange(1, 100), 960, 960, large)]
        full, best, manual = delivered(WIDTHS, sizes, groups), *oracle(WIDTHS, sizes, groups, None)
        reports.append((serialized(full), serialized(best), serialized(manual)))
        unknown += best is None
        if best:
            beneficial += best["charge"] < full["charge"]
            reversal += best["charge"] < manual["charge"]
        if choose:
            result = choose(WIDTHS, sizes, groups, None, PER_TRANSFORM, PER_BYTE)
            matches += result == best
    return dict(cases=count, matched=matches, cheaper=beneficial, missed_by_transform_only=reversal, unavailable=unknown,
                targets=sha256(as_json(reports).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.image_width_mix import choose_widths
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.image_width_mix":
            raise
        choose_widths = None
    rows = {name: sample(case, choose_widths) for name, case in cases().items()}
    rows["seeded"] = generated(contract["trials"], choose_widths)
    rows["seeded-feasible"] = generated(contract["trials"], choose_widths, feasible=True)
    return rows


def compare(rows, baseline, contract):
    for name, menu in contract["expected"].items():
        row, old = rows[name], baseline[name]
        if not (row["candidate"] == row["target"] and old["candidate"] is None
                and all(row[field] == old[field] for field in ("full", "target", "transform_only"))
                and (row["candidate"]["menu"] if row["candidate"] else None) == menu):
            return False
    for name in ("seeded", "seeded-feasible"):
        seed, old = rows[name], baseline[name]
        if not (seed["cases"] == seed["matched"] == contract["trials"] == old["cases"]
                and all(seed[key] == old[key] for key in ("cheaper", "missed_by_transform_only", "unavailable", "targets"))):
            return False
    seed = rows["seeded-feasible"]
    return (rows["popular-small"]["transform_only"]["variants"] < rows["popular-small"]["candidate"]["variants"]
            and Decimal(rows["popular-small"]["transform_only"]["charge"]) > Decimal(rows["popular-small"]["candidate"]["charge"])
            and seed["cheaper"] >= contract["minimum_cheaper"]
            and seed["missed_by_transform_only"] >= contract["minimum_missed"]
            and rows["seeded"]["unavailable"] >= contract["minimum_unavailable"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
