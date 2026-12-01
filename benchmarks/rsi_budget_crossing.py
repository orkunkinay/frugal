"""Compare repeated budget crossing searches against frozen forecast output."""

import argparse
from datetime import date, timedelta
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter, perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cost import quote
from engine.data import as_json, load
from engine.measurement import forecast

PROTOCOL = "rsi/budget-crossing-protocol-v1.json"
HARNESS = "benchmarks/rsi_budget_crossing.py"
SAVES = {"steady", "unbilled-variation", "already-reached"}


def fixture(name):
    start = date(2026, 11, 1)
    total = 0
    unbilled = 0
    points = []
    increments = [5, 7, 30, 12, 3, 4, 9] if name == "distinct-rates" else [10] * 7
    for day, amount in enumerate(increments, 1):
        total += amount
        unbilled += day * 2 if name == "unbilled-variation" else 4
        points.append(dict(through=(start + timedelta(days=day)).isoformat(), usage={
            "app/reads": {"unit": "count", "value": total},
            "log-bytes": {"unit": "bytes", "value": unbilled}}))
    meters = {"app/reads": "count"}
    if name == "missing-meter":
        meters["app/egress"] = "MB"
    cap = 30 if name == "already-reached" else 500 if name == "beyond-cycle" else 150
    model = dict(version=1, scope="fixture", start=start.isoformat(), end="2026-12-01", points=points,
                 source="synthetic baseline", coverage="partial" if name == "partial-coverage" else "complete",
                 accounts={"app": "example"}, currency="USD", billable_meters=meters, budget=cap)
    profile = dict(currency="USD", retrieved="2026-11-01", sources=["Frozen synthetic tariff"], fixed=10, credit=3,
                   meters={"reads": {"included": 5, "unit": "count", "credit_eligible": True,
                                     "tiers": [{"up_to": 100, "price": 1}, {"up_to": None, "price": 2}]}})
    as_of = "2027-11-30" if name == "stale-pricing" else "2026-11-08"
    return model, {"example": profile}, as_of


def measure(name):
    args = fixture(name)
    with patch("engine.measurement.quote", wraps=quote) as instrument:
        forecast_result = forecast(*args)
    samples = []
    for _ in range(11):
        started = perf_counter_ns()
        forecast(*args)
        samples.append(round((perf_counter_ns() - started) / 1000, 1))
    return dict(quotes=instrument.call_count, output_sha256=hashlib.sha256(as_json(forecast_result).encode()).hexdigest(),
                budget=forecast_result["budget"], distinct_unbilled=len(set(forecast_result["meters"]["log-bytes"]["rate_per_day"].values())),
                median_us=median(samples), samples_us=samples)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["shared-budget-crossing"]["scenarios"]
    started = perf_counter()
    rows = {name: measure(name) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/shared-budget-crossing-baseline.json")["rows"]
        passed = all(row["output_sha256"] == baseline[name]["output_sha256"]
                     and (row["quotes"] < baseline[name]["quotes"] if name in SAVES
                          else row["quotes"] == baseline[name]["quotes"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite="shared-budget-crossing", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
