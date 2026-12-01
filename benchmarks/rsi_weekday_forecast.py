"""Check weekly usage forecasts on held-out histories and shifted futures."""

import argparse
from datetime import date, timedelta
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.measurement import forecast

PROTOCOL = "rsi/weekday-forecast-protocol-v1.json"
HARNESS = "benchmarks/rsi_weekday_forecast.py"
START = date(2026, 11, 2)


def fixture(name):
    days = 24 if name == "partial-week" else 21
    horizon = 4 if name == "partial-week" else 7
    weekly = lambda day: 100 if day % 7 >= 5 else 10
    historical = [weekly(index) for index in range(days)]
    if name in {"flat", "single-spike"}:
        historical = [10] * days
    if name == "single-spike":
        historical[-2] = 210
    if name == "reverted-pattern":
        historical[-7:] = [10] * 7
    points = []
    total = 0
    for index, count in enumerate(historical):
        total += count
        if name == "recent-gap" and index == days - 3:
            continue
        through = START + timedelta(days=index + 1)
        points.append(dict(through=through.isoformat(), usage={"transfer": {"unit": "MB", "value": total}}))
    if name == "provisional-day":
        points.append(dict(through=(START + timedelta(days=days + 1)).isoformat(), complete=False,
                           usage={"transfer": {"unit": "MB", "value": 0}}))
    series = dict(version=1, scope="fixture", source="controlled daily replay", start=START.isoformat(),
                  end=(START + timedelta(days=days + horizon)).isoformat(), points=points)
    future = [weekly(index) for index in range(days, days + horizon)]
    if name in {"flat", "reverted-pattern", "future-change", "single-spike"}:
        future = [10] * horizon
    return series, sum(future)


def evaluate(name, baseline_only):
    series, future = fixture(name)
    ordinary = forecast(series)
    consumed = ordinary["meters"]["transfer"]["current"]
    projection = ordinary["projected"]["expected"]["transfer"]["value"] - consumed
    status = ("qualified" if name in {"weekly-stable", "partial-week", "provisional-day", "future-change"} else
              "insufficient-history" if name == "recent-gap" else "not-improved")
    errors = {"weekly-stable": 0, "partial-week": 0, "provisional-day": 0, "future-change": 180}
    row = dict(default_error=abs(projection - future), actual=future,
               expected_status=status, expected_error=errors.get(name))
    if baseline_only:
        return row
    result = forecast(dict(series, weekday=True))
    extra = result.pop("weekday")
    estimated = extra["usage"].get("transfer")
    error = None if estimated is None else abs(estimated["value"] - consumed - future)
    row.update(status=extra["meters"]["transfer"]["status"], observed_error=error,
               holdout=extra["meters"]["transfer"].get("holdout"), same_default=as_json(result) == as_json(ordinary))
    row["passes"] = row["same_default"] and row["status"] == status and error == errors.get(name)
    if status == "qualified":
        row["passes"] &= (error > row["default_error"] if name == "future-change" else error < row["default_error"])
    return row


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
    names = load(ROOT / PROTOCOL)["suites"]["weekday-validation"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name, args.baseline_only) for name in names}
    print(as_json(dict(version=1, suite="weekday-validation", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))))


if __name__ == "__main__":
    main()
