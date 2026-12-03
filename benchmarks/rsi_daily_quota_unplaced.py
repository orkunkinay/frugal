"""Check exact unavoidable excess across independent UTC quota windows."""

from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_daily_quota_windows import METER, envelope, stamp
from engine.daily_quota import daily_quota
from engine.data import as_json

SUITE = "daily-quota-unavoidable-operations"
PROTOCOL = "rsi/daily-quota-unplaced-protocol-v1.json"
HARNESS = "benchmarks/rsi_daily_quota_unplaced.py"
INPUTS = ("benchmarks/rsi_daily_quota_windows.py",)


def oracle(days, limit, cohorts):
    choices = [range(left, right + 1) for left, right, count in cohorts for _ in range(count)]
    return min(sum(max(0, allocation.count(day) - limit) for day in range(days))
               for allocation in product(*choices))


def observed(days, limit, cohorts, complete):
    item = daily_quota(envelope(days, limit, cohorts, complete))["meters"][METER]
    unplaced = item.pop("minimum_unplaced", None)
    certificate = item.pop("excess_windows", None)
    by_stamp = {stamp(index): index for index in range(days + 1)}
    valid = certificate is not None
    previous = total = 0
    for block in certificate or ():
        start, end = (by_stamp[block[key]] for key in ("start", "end"))
        count = sum(count for left, right, count in cohorts if start <= left <= right < end)
        capacity = (end - start) * limit
        valid &= (previous <= start < end and block["known_count"] == count
                  and block["capacity"] == capacity and count > capacity)
        previous = end
        total += count - capacity
    valid = valid and unplaced is not None and total == unplaced["lower"]
    return dict(unchanged=item, unplaced=unplaced, certificate=certificate, certificate_valid=valid)


def generated(contract):
    rng = Random(2203)
    expected, matched, valid, single_insufficient = [], 0, 0, 0
    prior = []
    for _ in range(contract["trials"]):
        days, limit = rng.randrange(1, 5), rng.randrange(0, 5)
        cohorts = []
        for _ in range(rng.randrange(0, 5)):
            first = rng.randrange(days)
            cohorts.append((first, rng.randrange(first, days), rng.randrange(0, 4)))
        complete = rng.randrange(4) > 0
        best = oracle(days, limit, cohorts)
        row = observed(days, limit, cohorts, complete)
        current = dict(lower=best, upper=best if complete else None)
        expected.append(current)
        prior.append(row["unchanged"])
        matched += row["unplaced"] == current
        valid += row["certificate_valid"]
        witness = row["unchanged"]["witness"]
        if witness and best > witness["known_count"] - witness["capacity"]:
            single_insufficient += 1
    return dict(matched=matched, certificates_valid=valid, trials=contract["trials"],
                single_witness_insufficient=single_insufficient,
                oracle=sha256(as_json(expected).encode()).hexdigest(),
                prior=sha256(as_json(prior).encode()).hexdigest())


def measure(contract):
    rows = {name: observed(*args) for name, args in contract["cases"].items()}
    rows["generated"] = generated(contract)
    return rows


def compare(rows, baseline, contract):
    generated, previous = rows["generated"], baseline["generated"]
    return (generated["matched"] == generated["certificates_valid"] == contract["trials"]
            and previous["matched"] == previous["certificates_valid"] == 0
            and generated["single_witness_insufficient"] == previous["single_witness_insufficient"] > 0
            and all(generated[key] == previous[key] for key in ("oracle", "prior", "trials"))
            and all(rows[name]["unchanged"] == baseline[name]["unchanged"]
                    and baseline[name]["unplaced"] is None and rows[name]["unplaced"] == bound
                    and rows[name]["certificate_valid"] for name, bound in contract["expected"].items())
            and rows["two-spikes"]["certificate"] == contract["separate_witnesses"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
