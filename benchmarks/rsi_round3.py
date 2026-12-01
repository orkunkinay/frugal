"""Evaluate reuse sweeps and explicit event forecasts against frozen arithmetic."""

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
from engine.model import simulate

PROTOCOL = "rsi/round3-protocol-v1.json"
HARNESS = "benchmarks/rsi_round3.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15).rstrip(b"\n")


def reuse_fixture():
    def account(fixed, meters):
        return dict(fixed=fixed, currency="USD", retrieved="2026-11-30",
                    sources=["Frozen synthetic tariff"], meters=meters)

    def meter(*tiers):
        return dict(unit="count", tiers=[dict(up_to=limit, price=price) for limit, price in tiers])

    profiles = {
        "origin": account(3, {"reads": meter((600, ".01"), (None, ".02"))}),
        "cache": account(".50", {"lookups": meter((None, ".001")),
                                 "residency": {"unit": "GB-month", "tiers": [{"up_to": None, "price": 1}]}}),
    }
    shared = dict(version=1, scope="paired synthetic billing", workload="catalogue-1000",
                  currency="USD", coverage="complete", metrics={"requests": {"unit": "count", "expression": "1000"}})
    term = dict(unit="count", source="Frozen fixture")
    baseline = dict(shared, accounts={"app": "origin"}, terms=[
        dict(term, meter="app/reads", expression="1000")])
    candidate = dict(shared, accounts={"app": "origin", "storage": "cache"},
                     variables={"reuse": dict(value=0, evidence="assumed", source="Frozen fixture")},
                     terms=[dict(term, meter="app/reads", expression="1000 * (1 - reuse)"),
                            dict(term, meter="storage/lookups", expression="1000"),
                            dict(term, meter="storage/residency", unit="GB-month", expression="15 * reuse")])
    return baseline, candidate, profiles


def reuse_sweep(scenarios, baseline_only):
    baseline, candidate, profiles = reuse_fixture()
    points = ["0", ".2", ".4", ".5", ".6", "1"]
    expected = list(map(Decimal, ["1.5", ".5", "-.5", "0", ".5", "2.5"]))
    rows = {}
    for name in scenarios:
        as_of = "2026-11-30" if name == "tier-crossings" else "2027-12-01"
        target = name == "tier-crossings"
        old = simulate(baseline, profiles, as_of, sensitivity=False)["scenarios"]["expected"]["pricing"]["modeled_total"]
        row = dict(baseline=old, expected_deltas=expected if target else [None] * len(points),
                   expected_brackets=[list(map(Decimal, [".2", ".4"]))] if target else [],
                   expected_ties=[Decimal(".5")] if target else [])
        if not baseline_only:
            from engine.comparison import sweep_workloads
            report = sweep_workloads(baseline, candidate, profiles, "requests", "reuse", points, as_of)
            row.update(observed_deltas=[point["delta"] for point in report["points"]],
                       observed_brackets=report["brackets"], observed_ties=report["ties"])
            row["passes"] = old == 17 and all(row["observed_" + key] == row["expected_" + key]
                                              for key in ("deltas", "brackets", "ties"))
        rows[name] = row
    return rows


def event_fixture(name):
    start = date(2026, 11, 1)
    cutoff = start + timedelta(days=14)
    end = cutoff + timedelta(days=7)

    def override(start_day, until_day, rate):
        return dict(meter="transfer", unit="MB", start=(cutoff + timedelta(days=start_day)).isoformat(),
                    end=(cutoff + timedelta(days=until_day)).isoformat(), rate_per_day=rate,
                    source="Synthetic schedule available at cutoff")

    series = dict(version=1, source="synthetic", scope="laboratory", start=start.isoformat(), end=end.isoformat(),
                  points=[dict(through=(start + timedelta(days=day)).isoformat(),
                               usage={"transfer": {"unit": "MB", "value": 100 * day}})
                          for day in range(1, 15)])
    if name == "staged-recovery":
        events = [override(0, 2, 220), override(2, 5, 160)]
        truth, expected_projection = 1120, 1120
    else:
        events = [override(1, 3, 300)]
        truth, expected_projection = (700 if name == "cancelled-event" else 1100), 1100
    return series, events, truth, expected_projection


def event_forecast(scenarios, baseline_only):
    output = {}
    for name in scenarios:
        series, events, truth, expected_projection = event_fixture(name)
        baseline = forecast(series)
        consumed = baseline["meters"]["transfer"]["current"]
        default = baseline["projected"]["expected"]["transfer"]["value"] - consumed
        row = dict(actual=truth, baseline_error=abs(default - truth),
                   expected_event_error=abs(expected_projection - truth))
        if not baseline_only:
            result = forecast(dict(series, events=events))
            conditional = result.pop("conditional")
            projected = conditional["usage"]["transfer"]["value"] - consumed
            row.update(candidate_error=abs(projected - truth), unchanged_default=as_json(result) == as_json(baseline))
            row["passes"] = row["unchanged_default"] and row["candidate_error"] == row["expected_event_error"] and (
                row["candidate_error"] > row["baseline_error"] if name == "cancelled-event"
                else row["candidate_error"] < row["baseline_error"])
        output[name] = row
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("reuse-sweep", "event-forecast"))
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        content = (ROOT / path).read_bytes()
        if git("show", f"{anchor}:{path}") != content.rstrip(b"\n"):
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(content)
    cases = load(ROOT / PROTOCOL)["suites"][args.suite]["scenarios"]
    started = perf_counter()
    run = reuse_sweep if args.suite == "reuse-sweep" else event_forecast
    rows = run(cases, args.baseline_only)
    print(as_json(dict(version=1, suite=args.suite, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))))


if __name__ == "__main__":
    main()
