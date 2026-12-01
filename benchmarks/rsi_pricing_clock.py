"""Replay a pricing freshness boundary while one analysis is in flight."""

import argparse
from contextlib import ExitStack
from datetime import date
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.comparison import compare_workloads
from engine.cost import quote
from engine.data import as_json, load
from engine.measurement import forecast
from engine.model import simulate

SUITE = "consistent-pricing-clock"
PROTOCOL = "rsi/pricing-clock-protocol-v1.json"
HARNESS = "benchmarks/rsi_pricing_clock.py"
FRESH = date(2026, 12, 1)
STALE = date(2026, 12, 2)
PROFILES = {"tariff": dict(currency="USD", fixed=0, retrieved="2026-11-30", valid_days=1,
                           sources=["fixture"], meters={"reads": dict(unit="count", tiers=[
                               dict(up_to=None, price=1)])})}


def workload():
    return dict(version=1, scope="fixture", workload="visits", currency="USD", coverage="complete",
                accounts={"app": "tariff"}, variables={
                    "traffic": dict(value=5, source="fixture", evidence="assumed", sensitivity=[2, 9])},
                terms=[dict(meter="app/reads", unit="count", source="fixture", expression="traffic")],
                metrics={"demand": dict(unit="visits", expression="traffic")},
                scenarios={"stress": {"traffic": 8}})


def history():
    return dict(version=1, scope="fixture", source="synthetic finalized counts", coverage="complete",
                start="2026-11-26", end="2026-12-26", budget=40, currency="USD",
                accounts={"app": "tariff"}, billable_meters={"app/reads": "count"},
                points=[dict(through=day, usage={"app/reads": dict(unit="count", value=value)})
                        for day, value in (("2026-11-28", 4), ("2026-11-30", 10))],
                events=[dict(meter="app/reads", unit="count", start="2026-12-02", end="2026-12-04",
                             rate_per_day=5, source="fixture")])


class DateType(type):
    def __instancecheck__(cls, value):
        return isinstance(value, date)


def run(name, *, transition):
    calls = 0

    class Clock(metaclass=DateType):
        @staticmethod
        def today():
            nonlocal calls
            calls += 1
            return STALE if name == "already-stale" or (transition and calls > 1) else FRESH

    with ExitStack() as context:
        context.enter_context(patch("engine.cost.date", Clock))
        # Older comparisons snap the clock in their own module.
        context.enter_context(patch("engine.comparison.date", Clock, create=True))
        if name == "simulation-rollover":
            report = simulate(workload(), PROFILES)
        elif name in {"forecast-rollover", "unpriced-forecast", "explicit-forecast", "already-stale"}:
            report = forecast(history(), None if name == "unpriced-forecast" else PROFILES,
                              FRESH.isoformat() if name == "explicit-forecast" else None)
        elif name == "comparison":
            original = workload()
            candidate = dict(original, terms=[dict(original["terms"][0], expression="traffic / 2")])
            report = compare_workloads(original, candidate, PROFILES, "demand")
        else:
            report = quote(PROFILES, {"app": "tariff"}, {"app/reads": dict(unit="count", value=5)}, "USD")
    if name == "simulation-rollover":
        freshness = [not item["pricing"]["stale"] for item in report["scenarios"].values()]
    elif "pricing" in report:
        freshness = [not item["stale"] for item in report["pricing"].values()]
        if report["conditional"]["pricing"]:
            freshness.append(not report["conditional"]["pricing"]["stale"])
    else:
        freshness = None
    return dict(clock_reads=calls, digest=hashlib.sha256(as_json(report).encode()).hexdigest(),
                freshness=freshness, crossing=report["budget"]["days_to_limit"] if report.get("budget") else None)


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
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    rows = {}
    for name in contract["scenarios"]:
        reference = run(name, transition=False)
        rows[name] = dict(run(name, transition=True), stable_digest=reference["digest"])
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["clock_reads"] == contract["expected_reads"][name]
                     and row["digest"] == row["stable_digest"] == baseline[name]["stable_digest"]
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
