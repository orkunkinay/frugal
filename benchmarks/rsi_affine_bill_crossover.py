"""Find missed architecture cost reversals and exact whole-demand ranges."""

from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import load

SUITE = "affine-bill-crossover"
PROTOCOL = "rsi/affine-bill-crossover-protocol-v1.json"
HARNESS = "benchmarks/rsi_affine_bill_crossover.py"
INDEX_STUDY = "rsi/evidence/d1-partial-index-tradeoff.json"


def arm(*rates, offset=0, slope=1, fixed=0, included=0, credit=0, **options):
    tariff = dict(included=included, tiers=[dict(up_to=boundary, price=price, per=per)
                                         for boundary, price, per in (rates or ((None, 1, 1),))], **options)
    return dict(offset=offset, slope=slope, fixed=fixed, residual_credit=credit, tariff=tariff)


def reference(variant, point):
    tariff = variant["tariff"]
    if "billing_increment" in tariff or not ("tiers" in tariff or "included" in tariff):
        return None
    quantity = Fraction(variant["offset"]) + Fraction(variant["slope"]) * point
    excess = max(0, quantity - Fraction(tariff.get("included", 0)))
    charged = previous = Fraction(0)
    for tier in tariff.get("tiers", []):
        end = tier["up_to"]
        units = excess if end is None else min(excess, Fraction(end) - previous)
        charged += units * Fraction(tier["price"]) / Fraction(tier["per"])
        excess -= units
        if end is None or not excess:
            break
        previous = Fraction(end)
    return None if excess else Fraction(variant["fixed"]) + max(0, charged - Fraction(variant["residual_credit"]))


def direction(left, right):
    if left is None or right is None:
        return "unknown"
    return "higher" if right > left else "lower" if right < left else "same"


def exhaustive(before, after, first, last):
    bands = []
    for position in range(first, last + 1):
        label = direction(reference(before, position), reference(after, position))
        if bands and bands[-1][2] == label:
            bands[-1][1] = position
        else:
            bands.append([position, position, label])
    return bands


def named():
    stages = load(ROOT / INDEX_STUDY)["rows"]["5"]
    index_arms = []
    for design in ("full", "partial"):
        stage = stages[design]["stage"]
        write_cost = Fraction(stage["archive_ingest"]["writes"] * 10000, 1000000)
        storage_cost = Fraction(stage["migration"]["bytes"], 10**9) * Fraction("0.75")
        fixed = write_cost + storage_cost
        fixed_text = str(Decimal(fixed.numerator) / Decimal(fixed.denominator))
        index_arms.append(arm((None, "0.001", 1000000), included=25000000000,
                             offset=25000000000 + stage["active_listing"]["reads"] * 100000,
                             slope=stage["archive_listing"]["reads"], fixed=fixed_text))
    return {
        "hidden-reversals": (arm(), arm((None, 3, 1), fixed=2, included=10), 0, 20),
        "fractional-root": (arm(), arm((None, 3, 1), fixed="2.5", included=10), 0, 20),
        "credit-and-allowance": (arm(included=3, credit=2), arm((None, 2, 1), included=7), 0, 18),
        "declining-quantity": (arm(slope=0, fixed=6), arm(offset=10, slope=-1), 0, 10),
        "capped-tariff": (arm(slope=0, fixed=4), arm((8, 1, 1)), 0, 15),
        "rounded-tariff": (arm(), arm(billing_increment=10), 0, 15),
        "single": (arm(), arm(fixed=4), 2, 2),
        "invalid-usage": (arm(), arm(offset=1, slope=-2), 0, 10),
        "large-d1": (*index_arms, 0, 10**12),
    }


def generated(seed, count):
    random = Random(seed)
    for _ in range(count):
        first, last = random.randrange(5), random.randrange(24, 61)
        variants = []
        for _ in range(2):
            slope = random.randrange(-3, 5)

            def rate():
                return random.randrange(9), random.choice([1, 2, 3, 7])

            left, right = random.randrange(1, 14), random.randrange(14, 50)
            tiers = [(left, *rate()), (right, *rate())]
            if random.randrange(4):
                tiers.append((None, *rate()))
            variants.append(arm(*tiers, offset=max(0, -slope * last) + random.randrange(11), slope=slope,
                                fixed=random.choice([0, 2, 9, "1.5", "7.33"]), included=random.randrange(20),
                                credit=random.randrange(13)))
        yield *variants, first, last


def measure(contract):
    candidate_path = ROOT / "benchmarks/fixtures/affine_bill_crossover.py"
    crossover = None
    if candidate_path.is_file():
        from benchmarks.fixtures.affine_bill_crossover import crossover

    rows = {}
    for name, (before, after, first, last) in named().items():
        reference_bands = exhaustive(before, after, first, last) if name not in ("large-d1", "invalid-usage") else None
        result = None
        if crossover is not None:
            try:
                result = crossover(before, after, first, last)
            except ValueError:
                result = "invalid"
        rows[name] = dict(oracle=reference_bands, candidate=result,
                          endpoint_directions=[direction(reference(before, point), reference(after, point))
                                               for point in (first, last)] if name != "invalid-usage" else [])
    tested = matched = points = evaluated = 0
    for before, after, first, last in generated(contract["seed"], contract["trials"]):
        tested += 1
        points += last - first + 1
        expected = exhaustive(before, after, first, last)
        if crossover is not None:
            result = crossover(before, after, first, last)
            matched += result["bands"] == expected
            evaluated += result["evaluations"]
    rows["seeded"] = dict(tested=tested, oracle_points=points, matched=matched, evaluations=evaluated)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["bands"].items():
        row, old = rows[name], baseline[name]
        if (old["candidate"] is not None or row["oracle"] != old["oracle"]
                or row["endpoint_directions"] != old["endpoint_directions"]):
            return False
        if expected == "invalid":
            if row["candidate"] != "invalid":
                return False
        elif (not isinstance(row["candidate"], dict) or row["candidate"]["bands"] != expected
              or (row["oracle"] is not None and row["oracle"] != expected)):
            return False
    sampled, previous = rows["seeded"], baseline["seeded"]
    return (sampled["tested"] == sampled["matched"] == previous["tested"] == contract["trials"]
            and sampled["oracle_points"] == previous["oracle_points"]
            and sampled["evaluations"] * contract["work_factor"] <= sampled["oracle_points"]
            and rows["large-d1"]["candidate"]["evaluations"] <= contract["large_eval_limit"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(INDEX_STUDY,))
