"""Compare daily quota bounds with exhaustive allocations of small reviewed cohorts."""

from datetime import date, timedelta
from hashlib import sha256
from importlib.util import find_spec
from itertools import product
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "daily-quota-window-bounds"
PROTOCOL = "rsi/daily-quota-windows-protocol-v1.json"
HARNESS = "benchmarks/rsi_daily_quota_windows.py"
FIRST = date(2026, 12, 1)
METER = "kv_keys_read"


def stamp(day):
    return (FIRST + timedelta(days=day)).isoformat() + "T00:00:00Z"


def envelope(days, limit, cohorts, complete=True):
    return dict(version=1, scope="fixture-kv-account", kind="projected",
                window=dict(start=stamp(0), end=stamp(days)),
                meters={METER: dict(limit=limit, coverage="complete" if complete else "partial",
                                   cohorts=[dict(count=count, window=dict(start=stamp(left), end=stamp(right + 1)))
                                            for left, right, count in cohorts])},
                disjoint_cohorts=True)


def measured(order, document):
    if order is None:
        return None
    details = order(document)["meters"][METER]
    return [details["peak"]["lower"], details["peak"]["upper"], details["status"]]


def oracle(days, cohorts, limit, complete):
    choices = [range(first, last + 1) for first, last, count in cohorts for _ in range(count)]
    peaks = []
    for allocation in product(*choices):
        peaks.append(max(allocation.count(day) for day in range(days)))
    low, high = min(peaks), max(peaks)
    status = ("exceeds" if low > limit else "unresolved" if not complete
              else "within" if high <= limit else "allocation-dependent")
    return [low, high if complete else None, status]


def fixtures(name, inputs):
    days, limit, cohorts, complete = inputs
    document = envelope(days, limit, cohorts, complete)
    if name == "midnight-crossing":
        document["meters"][METER]["cohorts"][0]["window"] = {
            "start": "2026-12-01T23:59:30Z", "end": "2026-12-02T00:00:30Z"
        }
        document["meters"][METER]["cohorts"][1]["window"] = {
            "start": "2026-12-02T23:59:30Z", "end": "2026-12-03T00:00:00Z"
        }
    return document


def generated(order, contract):
    random = Random(7519)
    expected, matched = [], 0
    for _ in range(contract["trials"]):
        days = random.randrange(1, 5)
        limit = random.randrange(1, 6)
        cohorts = []
        for _ in range(random.randrange(0, 5)):
            start = random.randrange(days)
            cohorts.append((start, random.randrange(start, days), random.randrange(0, 4)))
        complete = random.randrange(4) != 0
        value = oracle(days, cohorts, limit, complete)
        expected.append(value)
        matched += measured(order, envelope(days, limit, cohorts, complete)) == value
    return dict(matched=matched, oracle=sha256(as_json(expected).encode()).hexdigest(), trials=contract["trials"])


def invalid(order):
    if order is None:
        return None
    base = envelope(2, 100_000, [[0, 1, 10]])
    bad = [dict(base, disjoint_cohorts=False), dict(base, kind="assumed"),
           dict(base, window={"start": "2026-12-01T12:00:00Z", "end": stamp(3)}),
           envelope(63, 2, []), envelope(2, 3, [[0, 2, 10]]),
           envelope(2, 3, [[1, 0, 10]]), envelope(2, 3, [[0, 0, True]]),
           envelope(2, -1, []), envelope(2, 3, [[0, 0, -1]])]
    rejected = 0
    for case in bad:
        try:
            order(case)
        except ValueError:
            rejected += 1
    return rejected


def end_to_end(order):
    if order is None:
        return None
    with TemporaryDirectory() as folder:
        source = Path(folder) / "window.json"
        document = envelope(3, 100_000, [[0, 1, 200_001]])
        source.write_text(as_json(document))
        output = subprocess.check_output([sys.executable, ROOT / "scripts/frugal.py",
                                          "check-daily-quota", source], timeout=8)
        return json.loads(output) == json.loads(as_json(order(document)))


def measure(contract):
    order = None
    if find_spec("engine.daily_quota"):
        from engine.daily_quota import daily_quota

        order = daily_quota
    rows = {}
    for name, inputs in contract["cases"].items():
        complete = inputs[3]
        document = fixtures(name, inputs)
        result = measured(order, document)
        cohort_count = sum(cohort[2] for cohort in inputs[2])
        average_fits = complete and cohort_count <= inputs[0] * inputs[1]
        rows[name] = dict(result=result, period_average_fits=average_fits)
        if order and name == "forced-over-two-days":
            rows[name]["witness"] = order(document)["meters"][METER]["witness"]
    rows["generated"] = generated(order, contract)
    rows["invalid"] = invalid(order)
    rows["cli"] = end_to_end(order)
    return rows


def compare(rows, baseline, contract):
    generated, prior = rows["generated"], baseline["generated"]
    return (rows["invalid"] == 9 and baseline["invalid"] is None
            and rows["cli"] is True and baseline["cli"] is None
            and generated["matched"] == generated["trials"] == contract["trials"]
            and prior["matched"] == 0 and prior["oracle"] == generated["oracle"]
            and all(rows[name]["result"] == expected and baseline[name]["result"] is None
                    and rows[name]["period_average_fits"] == baseline[name]["period_average_fits"]
                    for name, expected in contract["expected"].items())
            and rows["forced-over-two-days"]["witness"] == contract["witness"]
            and rows["forced-over-two-days"]["period_average_fits"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
