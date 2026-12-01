"""Bound route changes when independently scoped ranked exports omit groups."""

import argparse
from copy import deepcopy
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load, number
from engine.imports import VERCEL_METRICS

SUITE = "route-change-bounds"
PROTOCOL = "rsi/route-change-bounds-protocol-v1.json"
HARNESS = "benchmarks/rsi_route_change_bounds.py"


def fixture(name):
    def pair(meter, total, groups, day):
        field = VERCEL_METRICS[meter][0]
        scope = dict(account="web", project="catalog", environment="production", filter="all-traffic",
                     window=dict(start=f"2026-11-{day}T00:00:00Z", end=f"2026-11-{day + 1}T00:00:00Z"))
        return dict(version=1, meter=meter,
                    ungrouped=dict(deepcopy(scope), summary=[{field: total}] if total is not None else []),
                    grouped=dict(deepcopy(scope), summary=[dict(route=route, **{field: value}) for route, value in groups]))

    meter = "origin_gb"
    baseline = pair(meter, 1000, [(1, 700), (2, 200)], 25)
    candidate = pair(meter, 1050, [(2, 400), (3, 600)], 26)
    if name == "null-group":
        candidate = pair(meter, 1050, [(1, None), (2, 400), (3, 600)], 26)
    if name == "no-total":
        candidate = pair(meter, None, [(2, 400), (3, 600)], 26)
    if name == "straddles-zero":
        baseline = pair(meter, 1300, [(1, 700), (2, 200)], 25)
        candidate = pair(meter, 550, [(2, 200), (3, 100)], 26)
    if name == "explicit-zero":
        baseline = pair(meter, 0, [(1, 0)], 25)
        candidate = pair(meter, 0, [(2, 0)], 26)
    if name == "native-cpu":
        baseline = pair("cpu_h", 3, [(1, 3)], 25)
        candidate = pair("cpu_h", 4, [(1, 4)], 26)
    if name == "overlap":
        candidate = pair(meter, 1050, [(2, 400), (3, 600)], 25)
    if name == "unequal-duration":
        for field in ("grouped", "ungrouped"):
            candidate[field]["window"]["end"] = "2026-11-26T12:00:00Z"
    if name == "inconsistent":
        candidate = pair(meter, 750, [(2, 400), (3, 600)], 26)
    if name == "internal-mismatch":
        candidate["grouped"]["filter"] = "cache-only"
    if name == "different-project":
        for field in ("grouped", "ungrouped"):
            candidate[field]["project"] = "other"
    if name == "different-meter":
        candidate = pair("invocations", 1050, [(2, 400), (3, 600)], 26)
    return dict(version=1, baseline=baseline, candidate=candidate)


def naive(doc):
    sides = []
    for key in ("baseline", "candidate"):
        report = doc[key]
        field = VERCEL_METRICS[report["meter"]][0]
        sides.append({row["route"]: row[field] or 0 for row in report["grouped"]["summary"]})
    before, after = sides
    return [[key, after.get(key, 0) - before.get(key, 0)] for key in sorted(before.keys() | after.keys())]


def small_number(value):
    return None if value is None else int(number(value, signed=True))


def evaluate(name, reference):
    doc = fixture(name)
    if reference:
        return dict(zero_imputed=naive(doc))
    from engine.imports import compare_vercel_attribution

    report = compare_vercel_attribution(doc)
    return dict(status=report["status"], result=[report["unit"], small_number(report["total_delta"])],
                routes=[[item["id"], small_number(item["delta"]["low"]), small_number(item["delta"]["high"]),
                         item["direction"]] for item in report["routes"]],
                safe=report["kind"] == "observability" and report["coverage"] == "partial" and "usage" not in report,
                blockers=report.get("blockers", []))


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
    rows = {name: evaluate(name, args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        reference = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["safe"] is True and [row[key] for key in ("status", "result", "routes", "blockers")]
                     == contract["expected"][name]
                     for name, row in rows.items())
        passed = passed and reference["shift"]["zero_imputed"] == [[1, -700], [2, 200], [3, 600]]
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
