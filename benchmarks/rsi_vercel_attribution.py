"""Reconcile bounded grouped route observations with independent Vercel totals."""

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
from engine.imports import VERCEL_METRICS, vercel_snapshot

SUITE = "vercel-group-attribution"
PROTOCOL = "rsi/vercel-attribution-protocol-v1.json"
HARNESS = "benchmarks/rsi_vercel_attribution.py"


def fixture(name):
    meter = "cpu_h" if name == "rounding" else "invocations" if name == "explicit-zero" else "origin_gb"
    field = VERCEL_METRICS[meter][0]
    metadata = dict(account="web", project="catalog", environment="production", filter="all-traffic",
                    window=dict(start="2026-11-25T00:00:00Z", end="2026-11-26T00:00:00Z"))
    amounts = ([3, 1, 2] if name == "rounding" else [0, 0, 0] if name == "explicit-zero"
               else [1_000_000_000, 200_000_000, 600_000_000])
    total = dict(deepcopy(metadata), summary=[{field: amounts[0]}])
    grouped = dict(deepcopy(metadata), summary=[
        {"route": 2, field: amounts[1]}, {"route": 1, field: amounts[2]}])
    if name == "no-total":
        total["summary"] = []
    if name == "no-groups":
        grouped["summary"] = []
    if name == "null-group":
        grouped["summary"][0][field] = None
    if name == "over-total":
        grouped["summary"][0][field] = 600_000_000
    if name == "duplicate":
        grouped["summary"][1]["route"] = grouped["summary"][0]["route"]
    if name == "raw-label":
        grouped["summary"][0]["route"] = "/users/PRIVATE_FIXTURE"
    if name == "extra-bucket":
        grouped["summary"][0]["timestamp"] = "2026-11-25T12:00:00Z"
    if name == "provider-remainder":
        grouped["summary"][0]["isRemainder"] = True
    if name == "project-mismatch":
        grouped["project"] = "other-project"
    if name == "env-mismatch":
        grouped["environment"] = "preview"
    if name == "filter-mismatch":
        total["filter"] = "cache-miss-only"
    if name == "window-mismatch":
        grouped["window"]["end"] = "2026-11-25T12:00:00Z"
    if name == "bad-meter":
        meter = "other"
    return dict(version=1, meter=meter, ungrouped=total, grouped=grouped)


def compact_decimal(value):
    return None if value is None else format(number(value).normalize(), "f")


def evaluate(name, reference):
    doc = fixture(name)
    if reference:
        if name == "bad-meter":
            return dict(legacy_total=None, legacy_accepts_group=False)
        total = vercel_snapshot(dict(version=1, account="web", source="local fixture", scope="catalog",
                                     exports={doc["meter"]: doc["ungrouped"]}))
        try:
            vercel_snapshot(dict(version=1, account="web", source="local fixture", scope="catalog",
                                 exports={doc["meter"]: doc["grouped"]}))
        except ValueError:
            accepts_groups = False
        else:
            accepts_groups = True
        return dict(legacy_total=compact_decimal(total["usage"]["web/" + doc["meter"]]["value"]),
                    legacy_accepts_group=accepts_groups)
    from engine.imports import vercel_attribution

    try:
        output = vercel_attribution(doc)
    except ValueError as error:
        return dict(status="invalid", totals=None, groups=None, mismatches=None,
                    safe="PRIVATE_FIXTURE" not in str(error))
    return dict(status=output["status"],
                totals=[compact_decimal(output[key]) for key in ("observed_total", "attributed", "unattributed")],
                groups=[[row["id"], compact_decimal(row["value"]), compact_decimal(row["share_of_total"])]
                        for row in output["groups"]],
                mismatches=output.get("mismatches"),
                safe=output["kind"] == "observability" and output["coverage"] == "partial"
                and "usage" not in output and "PRIVATE_FIXTURE" not in as_json(output))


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
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["safe"] is True and [row[key] for key in ("status", "totals", "groups", "mismatches")]
                     == contract["expected"][name]
                     and (row["totals"] is None or row["mismatches"] or row["totals"][0] == prior[name]["legacy_total"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
