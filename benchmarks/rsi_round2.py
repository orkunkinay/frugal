"""Run frozen forecast and cross-meter comparison experiments without cloud calls."""

import argparse
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json
from engine.measurement import forecast
from engine.model import simulate

PROTOCOL = "rsi/round2-protocol-v1.json"
HARNESS = "benchmarks/rsi_round2.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def forecast_document(history, horizon):
    start = date(2026, 11, 1)
    points = [{"through": (start + timedelta(days=day)).isoformat(),
               "usage": {"transfer": {"unit": "MB", "value": sum(history[:day])}}}
              for day in range(1, len(history) + 1)]
    return dict(version=1, source="synthetic", scope="benchmark", start=start.isoformat(),
                end=(start + timedelta(days=len(history) + horizon)).isoformat(), points=points)


def confirmed_level(history, fallback):
    """A recent level must be consistently outside its preceding noise band."""
    reference = median(history[-10:-3])
    mad = median(abs(value - reference) for value in history[-10:-3])
    recent = history[-3:]
    threshold = max(1, Decimal(reference) / 4, 4 * mad)
    if all(value - reference > threshold for value in recent) or all(reference - value > threshold for value in recent):
        return median(recent)
    return fallback


def regime(scenarios):
    workloads = {
        "stable": [100] * 28,
        "sustained-up": [100] * 14 + [300] * 14,
        "sustained-down": [300] * 14 + [100] * 14,
        "one-day-spike": [100] * 14 + [900] + [100] * 13,
        "three-day-spike": [100] * 14 + [900] * 3 + [100] * 11,
        "weekly": ([180] * 5 + [60] * 2) * 4,
    }
    output = {}
    for name in scenarios:
        data = workloads[name]
        errors = []
        for origin in range(10, len(data) - 2):
            history = data[:origin]
            baseline = forecast(forecast_document(history, 3))["meters"]["transfer"]["rate_per_day"]["expected"]
            candidate = confirmed_level(history, baseline)
            actual = sum(data[origin:origin + 3])
            errors.append((abs(3 * baseline - actual), abs(3 * candidate - actual)))
        before, after = (sum(column) for column in zip(*errors))
        output[name] = dict(origins=len(errors), baseline_error=before, candidate_error=after,
                            passes=after <= before)
    return output


def meter_fixture(candidate):
    rates = {"origin": "0.006", "database": "0.004", "cache_lookup": "0.001",
             "cache_write": "0.002", "regeneration": "0.02"}
    profiles = {
        "direct": {"currency": "USD", "retrieved": "2026-11-30", "sources": ["Synthetic test tariff"],
                   "fixed": 5, "meters": {key: dict(unit="count", tiers=[dict(up_to=None, price=value)])
                                          for key, value in rates.items()}},
        "cached": {"currency": "USD", "retrieved": "2026-11-30", "sources": ["Synthetic test tariff"],
                   "fixed": 7, "meters": {key: dict(unit="count", tiers=[dict(up_to=None, price=value)])
                                          for key, value in rates.items()}},
    }
    expressions = {"origin": "misses", "database": "misses", "cache_lookup": "lookups",
                   "cache_write": "writes", "regeneration": "refreshes"}
    values = dict(requests=1000, misses=650 if candidate else 1000, lookups=1000 if candidate else 0,
                  writes=650 if candidate else 0, refreshes=20 if candidate else 0)
    scenarios = {name: ({"misses": count, "writes": count} if candidate else {})
                 for name, count in {"warm": 200, "cold": 1000}.items()}
    scenarios["missing-cache"] = {"writes": None} if candidate else {}
    model = dict(version=1, scope="synthetic catalogue", workload="matched demand", currency="USD",
                 coverage="complete", accounts={"app": "cached" if candidate else "direct"},
                 required_meters={"app/" + key: "count" for key in rates},
                 variables={key: dict(value=value, evidence="assumed", source="Frozen fixture")
                            for key, value in values.items()}, scenarios=scenarios,
                 metrics={"requests": {"unit": "count", "expression": "requests"}},
                 terms=[dict(meter="app/" + key, unit="count", expression=expression, source="Frozen fixture")
                        for key, expression in expressions.items()])
    return model, profiles


def coupling(scenarios, baseline_only):
    baseline, profiles = meter_fixture(False)
    candidate, _ = meter_fixture(True)
    priced = simulate(baseline, profiles, "2026-11-30", sensitivity=False)["scenarios"]
    if not baseline_only:
        from engine.comparison import compare_workloads
        observed = compare_workloads(baseline, candidate, profiles, "requests", "2026-11-30")["scenarios"]
    truth = {
        "expected": ("1.20", "higher"),
        "warm": ("-4.20", "lower"),
        "cold": ("5.40", "higher"),
        "missing-cache": (None, "unknown"),
    }
    rows = {}
    for name in scenarios:
        delta, direction = truth[name]
        row = dict(baseline=priced[name]["pricing"]["modeled_total"],
                   expected_delta=None if delta is None else Decimal(delta), expected_direction=direction,
                   origin_only="same" if name == "cold" else "lower")
        if not baseline_only:
            row.update(observed_delta=observed[name]["delta"], observed_direction=observed[name]["direction"])
            row["passes"] = (row["baseline"] == 15 and row["observed_delta"] == row["expected_delta"]
                             and row["observed_direction"] == direction)
        rows[name] = row
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("regime-confirmation", "meter-coupling"))
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    revision = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{revision}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("benchmark or protocol changed since the anchor")
        digest.update(pinned)
    scenarios = json.loads((ROOT / PROTOCOL).read_bytes())["suites"][args.suite]["scenarios"]
    started = perf_counter()
    if args.suite == "regime-confirmation":
        if args.baseline_only:
            parser.error("regime-confirmation always reports both methods")
        rows = regime(scenarios)
        passed = all(row["passes"] for row in rows.values()) and any(
            row["candidate_error"] < row["baseline_error"] for row in rows.values())
    else:
        rows = coupling(scenarios, args.baseline_only)
        passed = None if args.baseline_only else all(row["passes"] for row in rows.values())
    print(as_json(dict(version=1, suite=args.suite, protocol_anchor=revision,
                       protocol_digest=digest.hexdigest(), candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), passed=passed, rows=rows)))


if __name__ == "__main__":
    main()
