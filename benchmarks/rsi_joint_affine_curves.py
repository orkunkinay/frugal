"""Compare exact demand ranges from multiple metered quantities and shared credits."""

from fractions import Fraction
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_affine_bill_crossover import arm, direction, reference
from engine.data import load

SUITE = "joint-affine-account-curves"
PROTOCOL = "rsi/joint-affine-curves-protocol-v1.json"
HARNESS = "benchmarks/rsi_joint_affine_curves.py"
INDEX_STUDY = "rsi/evidence/d1-partial-index-tradeoff.json"
INPUTS = ("benchmarks/rsi_affine_bill_crossover.py", INDEX_STUDY)


def account(*meters, fee=0, credit=0):
    return dict(meters=meters, fee=fee, credit=credit)


def oracle_price(accounts, point):
    total = Fraction(0)
    unavailable = False
    for spec in accounts:
        gross = eligible = Fraction(0)
        for meter in spec["meters"]:
            charge = reference(meter, point)
            if charge is None:
                unavailable = True
                continue
            gross += charge
            if meter["tariff"].get("credit_eligible"):
                eligible += charge
        total += Fraction(spec["fee"]) + gross - min(eligible, Fraction(spec["credit"]))
    return None if unavailable else total


def oracle_bands(before, after, first, last):
    result = []
    for point in range(first, last + 1):
        label = direction(oracle_price(before, point), oracle_price(after, point))
        if result and result[-1][2] == label:
            result[-1][1] = point
        else:
            result.append([point, point, label])
    return result


def index_scope(stage):
    reads = arm((None, ".001", 1000000), included=25000000000,
                offset=25000000000 + stage["active_listing"]["reads"] * 100000,
                slope=stage["archive_listing"]["reads"])
    writes = arm((None, "1", 1000000), included=50000000, offset=49000000,
                 slope=stage["archive_ingest"]["writes"] // 48)
    storage = arm((None, ".75", 1), included=5, offset=5 + Fraction(stage["migration"]["bytes"], 10**9), slope=0)
    return [account(reads, writes, fee=5), account(storage)]


def named():
    study = load(ROOT / INDEX_STUDY)["rows"]["5"]
    full, partial = (index_scope(study[variant]["stage"]) for variant in ("full", "partial"))
    eligible = arm(credit_eligible=True)
    double = arm(slope=2, credit_eligible=True)
    return {
        "pool-once": ([account(eligible, eligible, credit=4)], [account(eligible, double, credit=4)], 0, 10),
        "pooled-knot": ([account(arm())], [account(eligible, double, fee=2, credit=30)], 0, 20),
        "independent-pools": ([account(eligible, eligible, credit=4)],
                              [account(eligible, credit=4), account(eligible, credit=4)], 0, 10),
        "capped": ([account(arm(slope=0), fee=4)], [account(arm((8, 1, 1)), arm(slope=0))], 0, 15),
        "rounded": ([account(arm())], [account(arm(), arm(billing_increment=10))], 0, 15),
        "joint-d1": (full, partial, 0, 10**12),
    }


def seeded(seed, trials):
    random = Random(seed)
    for _ in range(trials):
        first, last = random.randrange(8), random.randrange(105, 222)
        variants = []
        for _ in range(2):
            group = []
            for _ in range(random.randrange(1, 3)):
                meters = []
                for _ in range(random.randrange(2, 4)):
                    split = random.randrange(10, 120)
                    tiers = [(split, random.randrange(7), random.randrange(1, 9))]
                    if random.randrange(8):
                        tiers.append((None, random.randrange(7), random.randrange(1, 9)))
                    slope = random.randrange(-3, 6)
                    meters.append(arm(*tiers, offset=max(0, -slope * last) + random.randrange(10), slope=slope,
                                      included=random.randrange(25), credit_eligible=bool(random.randrange(2))))
                group.append(account(*meters, fee=random.randrange(14), credit=random.randrange(25)))
            variants.append(group)
        yield *variants, first, last


def measure(contract):
    candidate_path = ROOT / "benchmarks/fixtures/joint_affine_curves.py"
    joint_ranges = None
    if candidate_path.is_file():
        from benchmarks.fixtures.joint_affine_curves import joint_ranges

    rows = {}
    for name, (before, after, first, last) in named().items():
        rows[name] = dict(oracle=oracle_bands(before, after, first, last) if name != "joint-d1" else None,
                          candidate=joint_ranges(before, after, first, last) if joint_ranges is not None else None)
    points = total_work = samples = 0
    matched = evaluations = meter_evaluations = 0
    for before, after, first, last in seeded(contract["seed"], contract["trials"]):
        count = last - first + 1
        meter_count = sum(len(item["meters"]) for item in before + after)
        points += count
        expected = oracle_bands(before, after, first, last)
        total_work += count * meter_count
        samples += 1
        if joint_ranges is not None:
            result = joint_ranges(before, after, first, last)
            matched += result["bands"] == expected
            evaluations += result["evaluations"]
            meter_evaluations += result["meter_evaluations"]
    rows["seeded"] = dict(cases=samples, points=points, full_meter_positions=total_work, matched=matched,
                          evaluations=evaluations, meter_evaluations=meter_evaluations)
    return rows


def compare(rows, before, contract):
    for name, bands in contract["expected"].items():
        row, prior = rows[name], before[name]
        if (prior["candidate"] is not None or row["oracle"] != prior["oracle"]
                or not isinstance(row["candidate"], dict) or row["candidate"]["bands"] != bands
                or (row["oracle"] is not None and row["oracle"] != bands)):
            return False
    values, baseline = rows["seeded"], before["seeded"]
    return (values["cases"] == baseline["cases"] == values["matched"] == contract["trials"]
            and values["points"] == baseline["points"] and values["full_meter_positions"] == baseline["full_meter_positions"]
            and 0 < values["meter_evaluations"] * contract["work_factor"] <= values["full_meter_positions"]
            and 0 < rows["joint-d1"]["candidate"]["meter_evaluations"] <= contract["large_eval_limit"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
