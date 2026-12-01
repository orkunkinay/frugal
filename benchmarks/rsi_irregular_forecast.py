"""Measure forecast error when cumulative samples arrive at uneven intervals."""

import argparse
from datetime import date, timedelta
from decimal import Decimal
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.measurement import forecast

SUITE = "irregular-forecast-duration"
PROTOCOL = "rsi/irregular-forecast-protocol-v1.json"
HARNESS = "benchmarks/rsi_irregular_forecast.py"
START = date(2026, 1, 1)
HOLDOUT_DAYS = 5
METER = "origin"

# Give sampling intervals as (days, daily units). Holdout demand is separate.
CASES = {
    "daily-flat": ([(1, 100)] * 7, [100] * 5),
    "daily-even-median": ([(1, rate) for rate in [60, 80, 90, 110, 120, 140]],
                          [90, 110, 100, 120, 80]),
    "irregular-flat": ([(1, 100), (4, 100), (2, 100), (6, 100), (1, 100)], [100] * 5),
    "oversampled-burst": ([(5, 120), (7, 100), (6, 100)] + [(1, 220)] * 4, [100] * 5),
    "old-burst-in-a-gap": ([(15, 220)] + [(1, 100)] * 6, [100] * 5),
    "sustained-rise": ([(15, 100), (2, 100)] + [(1, 175)] * 5, [175] * 5),
    "sustained-fall": ([(15, 175), (2, 175)] + [(1, 100)] * 5, [100] * 5),
    "under-sampled-rise": ([(1, 100)] * 6 + [(11, 150)], [150] * 5),
    "provider-fills-a-gap": ([(1, 100)] * 4 + [(10, 120), (1, 100), (2, 100)],
                             [90, 110, 100, 120, 80]),
}


def measure(name, candidate):
    samples, holdout = CASES[name]
    assert len(holdout) == HOLDOUT_DAYS
    through = START
    current = 0
    points = []
    for days, rate in samples:
        through += timedelta(days=days)
        current += days * rate
        points.append(dict(through=through.isoformat(), usage={METER: dict(value=current, unit="MB")}))
    end = through + timedelta(days=HOLDOUT_DAYS)
    series = dict(version=1, scope="synthetic origin meter", source="frozen local fixture",
                  start=START.isoformat(), end=end.isoformat(), points=points)
    result = forecast(series)
    before = result["projected"]["expected"][METER]["value"]
    after = before if candidate is None else current + candidate(samples[-7:]) * HOLDOUT_DAYS
    return dict(current=current, baseline=before, candidate=after, actual=current + sum(holdout))


def quality(rows, contract):
    errors = [(abs(Decimal(row["baseline"]) - row["actual"]), abs(Decimal(row["candidate"]) - row["actual"]))
              for row in rows.values()]
    return (all(after <= before for before, after in errors)
            and sum(after < before for before, after in errors) >= contract["minimum_improved"])


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen protocol")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    candidate = None
    if not args.baseline:
        from benchmarks.prototypes.duration_weighted_forecast import weighted_median

        candidate = weighted_median
    started = perf_counter()
    rows = {name: measure(name, candidate) for name in contract["scenarios"]}
    elapsed_ms = round((perf_counter() - started) * 1000)
    passed = quality(rows, contract)
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=elapsed_ms, rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
