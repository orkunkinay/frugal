"""Reconcile published Ambleout route observations with archived independent totals."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load, number
from engine.imports import VERCEL_METRICS, vercel_attribution

SUITE = "ambleout-archived-routes"
PROTOCOL = "rsi/ambleout-attribution-protocol-v1.json"
HARNESS = "benchmarks/rsi_ambleout_attribution.py"
COUNTERS = "benchmarks/fixtures/ambleout/vercel.json"
ROUTES = "benchmarks/fixtures/ambleout/vercel-routes.json"


def fixture(name, totals, routes):
    meter = "invocations" if name in {"invocations", "overlap", "wrong-window"} else "origin_gb"
    field, _, multiplier = VERCEL_METRICS[meter]
    key = "invocations" if meter == "invocations" else "origin_bytes"
    observations = routes["routes"][:2] if name == "one-route-omitted" else routes["routes"]
    scope = dict(account="web", project="ambleout", environment="production",
                 filter="case-study-window", window=routes["window"])
    total = dict(scope, summary=totals["exports"][meter]["summary"])
    grouped = dict(scope, summary=[dict(route=row["route"], **{field: row[key]}) for row in observations])
    if name == "wrong-window":
        grouped["window"] = dict(scope["window"], end="2026-11-30T12:00:00Z")
    if name == "overlap":
        grouped["summary"].append(dict(route=4, **{field: total["summary"][0][field]}))
    if name == "without-independent-total":
        total["summary"] = []
    return dict(version=1, meter=meter, ungrouped=total, grouped=grouped), multiplier


def evaluate(name, totals, routes, baseline):
    sample, multiplier = fixture(name, totals, routes)
    if baseline:
        field = VERCEL_METRICS[sample["meter"]][0]
        rows = sample["ungrouped"]["summary"]
        return dict(total=rows[0][field] if rows else None,
                    grouped=sum(row[field] for row in sample["grouped"]["summary"]))
    report = vercel_attribution(sample)

    def native(value):
        return None if value is None else int(number(value) * multiplier)

    return dict(status=report["status"],
                quantities=[native(report[key]) for key in ("observed_total", "attributed", "unattributed")],
                shares=[str(row["share_of_total"]) if row["share_of_total"] is not None else None
                        for row in report["groups"]],
                kind=report["kind"], coverage=report["coverage"], admits_billing="usage" in report)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS, COUNTERS, ROUTES):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol, runner or archived inputs differ from their anchor")
        if path in (PROTOCOL, HARNESS):
            digest.update(frozen)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    totals, routes = (load(ROOT / path) for path in (COUNTERS, ROUTES))
    if not all(boundary in totals["source"] for boundary in routes["window"].values()):
        raise ValueError("the recorded source text disagrees with the archived window")
    started = perf_counter()
    rows = {name: evaluate(name, totals, routes, args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["kind"] == "observability" and row["coverage"] == "partial" and not row["admits_billing"]
                     and [row[key] for key in ("status", "quantities")] == contract["expected"][name]
                     and (name == "wrong-window" or row["quantities"][:2] ==
                          [prior[name]["total"], prior[name]["grouped"]])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
