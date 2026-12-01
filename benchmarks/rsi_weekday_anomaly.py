"""Check an anomaly signal against the same weekday's earlier observations."""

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

PROTOCOL = "rsi/seasonal-anomaly-protocol-v1.json"
HARNESS = "benchmarks/rsi_weekday_anomaly.py"
START = date(2026, 11, 2)


def fixture(name):
    length = 24 if name == "weekday-spike" else 21
    daily = [100 if index % 7 >= 5 else 10 for index in range(length)]
    if name == "weekend-spike":
        daily[-1] = 400
    if name == "weekday-spike":
        daily[-1] = 60
    if name == "irregular":
        daily = [10] * length
        daily[-1] = 160
    points, total = [], 0
    for index, value in enumerate(daily):
        total += value
        if name == "recent-gap" and index == length - 3:
            continue
        points.append(dict(through=(START + timedelta(days=index + 1)).isoformat(),
                           usage={"transfer": dict(unit="MB", value=total)}))
    if name == "provisional":
        points.append(dict(through=(START + timedelta(days=length + 1)).isoformat(), complete=False,
                           usage={"transfer": dict(unit="MB", value=total + 5000)}))
    return dict(version=1, scope="lab", source="frozen daily snapshots", start=START.isoformat(),
                end=(START + timedelta(days=length + 7)).isoformat(), points=points, weekday=True)


EXPECTED = {
    "routine-weekend": (False, "100", "100", 2),
    "weekend-spike": (True, "100", "400", 2),
    "weekday-spike": (True, "10", "60", 3),
    "provisional": (False, "100", "100", 2),
    "recent-gap": None,
    "irregular": None,
}


def evaluate(name):
    report = forecast(fixture(name))
    detail = report["weekday"]["meters"]["transfer"]
    newest = detail.pop("latest_comparison", None)
    if newest is not None:
        newest = [newest["upward_anomaly"], str(newest["expected"]), str(newest["actual"]), newest["comparable_days"]]
    return dict(expected=EXPECTED[name], observed=newest, ordinary=report["meters"]["transfer"]["upward_anomaly"],
                unchanged_digest=hashlib.sha256(as_json(report).encode()).hexdigest())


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
    names = load(ROOT / PROTOCOL)["suites"]["weekday-anomaly"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/weekday-anomaly-baseline.json")["rows"]
        passed = all(as_json(row["observed"]) == as_json(row["expected"])
                     and row["unchanged_digest"] == baseline[name]["unchanged_digest"]
                     and row["ordinary"] is baseline[name]["ordinary"] for name, row in rows.items())
    print(as_json(dict(version=1, suite="weekday-anomaly", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
