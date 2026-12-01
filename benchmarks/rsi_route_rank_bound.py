"""Validate optional rank evidence against default route-change bounds."""

import argparse
from copy import deepcopy
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.imports import compare_vercel_attribution

SUITE = "route-rank-tail"
PROTOCOL = "rsi/route-rank-tail-protocol-v1.json"
HARNESS = "benchmarks/rsi_route_rank_bound.py"
METRIC = "vercel_function_invocation_fot_out_bytes_sum"


def side(total, routes, date):
    scope = dict(account="web", project="catalog", environment="production", filter="all",
                 window=dict(start=f"2026-11-{date}T00:00:00Z", end=f"2026-11-{date + 1}T00:00:00Z"))
    return dict(version=1, meter="origin_gb", ungrouped=dict(scope, summary=[
        {METRIC: total}] if total is not None else []),
        grouped=dict(scope, summary=[dict(route=key, **{METRIC: value}) for key, value in routes]))


def fixture(key):
    limit, mode = 2, "exact-value-descending"
    total, routes = 1000, [(1, 400), (2, 50)]
    after_routes = [(3, 400), (1, 350)]
    if key == "missing-total":
        total = None
    if key == "remainder-tighter":
        total = 480
    if key == "null":
        routes = [(1, 400), (2, None)]
    if key == "unordered":
        routes.reverse()
    if key == "unfilled-limit":
        limit = 3
    if key == "ranked-by-count":
        mode = "exact-count-descending"
    if key == "approximate":
        mode = "approximate-value-descending"
    if key == "tied":
        after_routes = [(1, 350), (3, 50)]
    if key == "malformed-limit":
        limit = True
    before = side(total, routes, 25)
    if key != "default":
        before["grouped"]["selection"] = dict(mode=mode, limit=limit)
    return dict(version=1, baseline=before, candidate=side(1000, after_routes, 26))


def inspect(name, baseline):
    doc = fixture(name)
    plain = deepcopy(doc)
    plain["baseline"]["grouped"].pop("selection", None)
    default = compare_vercel_attribution(plain)
    ordinary = hashlib.sha256(as_json(default).encode()).hexdigest()
    if baseline:
        report = default
    else:
        try:
            report = compare_vercel_attribution(doc)
        except ValueError:
            return dict(direction="invalid", bounds=None, ranking=None, ordinary=ordinary)
    result = next(item for item in report["routes"] if item["id"] == 3)
    bounds = [None if result["delta"][name] is None else int(result["delta"][name])
              for name in ("low", "high")]
    rank = report.get("ranking", {}).get("baseline")
    ranking = None if rank is None else [
        rank["status"], None if rank["omitted_max"] is None else int(rank["omitted_max"])]
    return dict(direction=result["direction"], bounds=bounds, ranking=ranking, ordinary=ordinary)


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
    rows = {name: inspect(name, args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["ordinary"] == prior[name]["ordinary"]
                     and [row[field] for field in ("direction", "bounds", "ranking")] == contract["expected"][name]
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
