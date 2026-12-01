"""Check separation of Supabase cached and uncached dashboard egress."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.reconciliation import reconcile
from scripts import frugal

PROTOCOL = "rsi/supabase-egress-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_egress.py"


def fixture(name):
    scope = "org-cycle"
    period = dict(start="2026-11-01T00:00:00Z", end="2026-12-01T00:00:00Z")

    def reading(identity, **values):
        usage = {"db/" + key + "_egress_gb": dict(unit="GB", value=value) for key, value in values.items()}
        return dict(id=identity, kind="observability", scope=scope, window=period, usage=usage)

    total, cached = 1100, 800
    if name == "split-source":
        total, cached = "450.25", "150.25"
    if name == "real-zero":
        total, cached = 0, 0
    if name == "inconsistent-total":
        total = 500
    sources = [reading("all", total=total, cached=cached)]
    if name in {"split-source", "mixed-projects", "mixed-windows"}:
        sources = [reading("total", total=total), reading("cached", cached=cached)]
    if name == "mixed-projects":
        sources[1]["scope"] = "project-only"
    if name == "mixed-windows":
        sources[1]["window"] = dict(period, start="2026-11-02T00:00:00Z")
    if name == "duplicate-total":
        sources.append(reading("duplicate", total=total))
    if name == "missing-cache":
        sources[0]["usage"].pop("db/cached_egress_gb")
    return dict(version=1, scope=scope, account="db", window=period, snapshots=sources)


EXPECTED = {
    "same-scope": dict(status="split", uncached="300", cached="800"),
    "split-source": dict(status="split", uncached="300.00", cached="150.25"),
    "real-zero": dict(status="split", uncached="0", cached="0"),
    "missing-cache": dict(status="incomplete", uncached=None, cached=None),
    "inconsistent-total": dict(status="inconsistent-total", uncached=None, cached=None),
    "mixed-projects": dict(status="incomplete", uncached=None, cached=None),
    "mixed-windows": dict(status="incomplete", uncached=None, cached=None),
    "duplicate-total": dict(status="incomplete", uncached=None, cached="800"),
    "billing-unknown": dict(status="unavailable", uncached=None, cached=None),
}


def evaluate(name):
    document = fixture(name)
    with TemporaryDirectory() as directory:
        path = Path(directory) / "supabase.json"
        path.write_text(as_json(document))
        args = frugal.cli().parse_args(["import-supabase", str(path)])
        report, status = frugal.run(args)
    assert status == 0 and report["kind"] == "observability" and report["evidence"] == "inferred"
    assert report["coverage"] == "partial" and all(item["value"] is None for item in report["usage"].values())
    if name == "billing-unknown":
        required = {key: dict(unit="GB", kind="billing") for key in ("db/egress_gb", "db/cached_egress_gb")}
        reconciled = reconcile(dict(document, required=required, snapshots=[dict(report, id="derived")]))
        assert reconciled["coverage"] == "partial"
        meter = reconciled["meters"]["db/egress_gb"]
        return dict(status=meter["status"], uncached=meter["value"],
                    cached=reconciled["meters"]["db/cached_egress_gb"]["value"])
    return dict(status=report["status"], uncached=report["estimates"]["db/egress_gb"]["value"],
                cached=report["estimates"]["db/cached_egress_gb"]["value"])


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
    names = load(ROOT / PROTOCOL)["suites"]["supabase-egress-split"]["scenarios"]
    started = perf_counter()
    rows = {name: dict(expected=EXPECTED[name], observed=None if args.baseline_only else evaluate(name)) for name in names}
    passed = None if args.baseline_only else all(as_json(row["observed"]) == as_json(row["expected"]) for row in rows.values())
    print(as_json(dict(version=1, suite="supabase-egress-split", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
