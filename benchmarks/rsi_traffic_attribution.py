"""Evaluate observed origin transfer per thousand project requests."""

import argparse
import hashlib
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.imports import compare_vercel_attribution

SUITE = "traffic-adjusted-attribution"
PROTOCOL = "rsi/traffic-adjusted-attribution-protocol-v1.json"
HARNESS = "benchmarks/rsi_traffic_attribution.py"
ORIGIN = "vercel_function_invocation_fot_out_bytes_sum"
REQUESTS = "vercel_request_count_count"


def reading(day, total, groups):
    window = dict(start=f"2026-01-{day:02d}T00:00:00Z", end=f"2026-01-{day + 1:02d}T00:00:00Z")
    scope = dict(account="web", project="store", environment="production", filter="all-traffic", window=window)
    return dict(version=1, meter="origin_gb",
                ungrouped=dict(scope, summary=[] if total is None else [{ORIGIN: total}]),
                grouped=dict(scope, summary=[dict(route=key, **{ORIGIN: value}) for key, value in groups.items()]))


def fixture(name):
    before, after = reading(1, 800, {1: 400, 2: 400}), reading(2, 1600, {1: 800, 2: 800})
    first, second = 1000, 2000
    if name == "gross-up-intensity-down":
        after = reading(2, 1600, {1: 700, 2: 900})
    elif name == "omitted":
        before, after = reading(1, 800, {1: 600, 2: 200}), reading(2, 1600, {2: 1200})
    elif name == "exact-rank":
        before, after = reading(1, 800, {1: 500, 2: 300}), reading(2, None, {2: 300})
        after["grouped"]["selection"] = {"mode": "exact-value-descending", "limit": 1}
    elif name == "uncertain":
        before, after = reading(1, 800, {1: 200, 2: 600}), reading(2, 1600, {2: 1000})
    elif name == "zero":
        first = 0
    elif name == "missing":
        second = None
    elif name == "invalid-count":
        second = "2000.5"
    elif name == "rounding-boundary":
        before, after = reading(1, 1, {1: 1}), reading(2, 1, {1: 1})
        first, second = 10**20, 10**20 + 1
    elif name == "incomparable":
        after = reading(1, 1600, {1: 800})

    requests = {}
    for side, sample, count in [("baseline", before, first), ("candidate", after, second)]:
        scope = {key: value for key, value in sample["ungrouped"].items() if key != "summary"}
        requests[side] = dict(scope, summary=[] if count is None else [{REQUESTS: count}])
    if name == "wrong-window":
        requests["candidate"]["window"] = before["ungrouped"]["window"]
    elif name == "wrong-filter":
        requests["baseline"]["filter"] = "a-different-population"
    document = dict(version=1, baseline=before, candidate=after)
    if name != "ordinary":
        document["reference_requests"] = requests
    return document


def interval(value):
    def formatted(amount):
        if amount is None:
            return None
        return "0" if not amount else format(Decimal(amount).normalize(), "f")

    return None if value is None else [formatted(value["low"]), formatted(value["high"])]


def measure(name, baseline):
    document = fixture(name)
    if baseline:
        document.pop("reference_requests", None)
    try:
        report = compare_vercel_attribution(document)
    except ValueError as error:
        return dict(raw=None, traffic=dict(error=str(error)))
    traffic = report.pop("traffic_adjusted", None)
    digest = hashlib.sha256(as_json(report).encode()).hexdigest()
    if traffic and traffic["status"] == "comparable":
        assert traffic["unit"] == "bytes" and traffic["per_requests"] == 1000
        route = next(row for row in traffic["routes"] if row["id"] == 1)
        traffic = dict(status=traffic["status"], direction=route["direction"],
                       route=interval(route["delta"]), total=interval(traffic["total_delta"]))
    return dict(raw=digest, traffic=traffic)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    rows = {name: measure(name, args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["traffic"] == contract["expected"][key]
                     and row["raw"] == (None if key == "invalid-count" else baseline[key]["raw"])
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
