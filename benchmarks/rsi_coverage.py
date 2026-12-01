"""Audit evidence coverage against an archived incident and boundary controls."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json
from engine.imports import vercel_snapshot

PROTOCOL = "rsi/coverage-protocol-v1.json"
HARNESS = "benchmarks/rsi_coverage.py"
ARCHIVE = "benchmarks/fixtures/ambleout/vercel.json"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def fixture(name, archived):
    scope = archived["scope"]
    window = dict(start="2026-11-24T00:00:00Z", end="2026-11-30T14:00:00Z")
    snapshots = [dict(id="vercel-observability", kind="observability", window=window, scope=scope,
                      usage=vercel_snapshot(archived)["usage"])]
    if name != "archived-observability":
        bill = dict(id="synthetic-bill", kind="billing", window=window, scope=scope,
                    usage={"web/origin_gb": {"unit": "GB", "value": 12},
                           "db/egress_gb": {"unit": "GB", "value": 3}})
        if name == "wrong-window":
            bill["window"] = dict(window, start="2026-11-25T00:00:00Z")
        if name == "wrong-unit":
            bill["usage"]["web/origin_gb"]["unit"] = "MB"
        snapshots.append(bill)
        if name == "duplicate":
            snapshots.append(dict(bill, id="another-bill"))
    return dict(version=1, scope=scope, window=window, snapshots=snapshots,
                required={"web/origin_gb": {"unit": "GB", "kind": "billing"},
                          "db/egress_gb": {"unit": "GB", "kind": "billing"},
                          "web/invocations": {"unit": "count", "kind": "observability"}})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(pinned)
    protocol = json.loads(git("show", f"{anchor}:{PROTOCOL}"))
    archived = json.loads(git("show", f"{anchor}:{ARCHIVE}"))
    started = perf_counter()
    targets = {
        "archived-observability": ["unavailable", "unavailable"],
        "matched-bill": ["matched", "matched"],
        "wrong-window": ["unavailable", "unavailable"],
        "wrong-unit": ["incompatible-unit", "matched"],
        "duplicate": ["conflict", "conflict"],
    }
    rows = {}
    for name in protocol["suites"]["usage-coverage"]["scenarios"]:
        document = fixture(name, archived)
        expected = dict(zip(("web/origin_gb", "db/egress_gb"), targets[name]))
        expected["web/invocations"] = "matched"
        row = dict(expected=expected, archive_invocations=586959)
        if not args.baseline_only:
            from engine.reconciliation import reconcile
            report = reconcile(document)
            row.update(observed={key: value["status"] for key, value in report["meters"].items()},
                       observed_invocations=report["meters"]["web/invocations"]["value"],
                       coverage=report["coverage"])
            row["passes"] = (row["observed"] == expected and row["observed_invocations"] == 586959
                             and report["coverage"] == ("complete" if name == "matched-bill" else "partial"))
        rows[name] = row
    print(as_json(dict(version=1, suite="usage-coverage", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))))


if __name__ == "__main__":
    main()
