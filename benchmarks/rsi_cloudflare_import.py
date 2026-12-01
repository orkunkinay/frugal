"""Validate the narrow offline Cloudflare Workers analytics adapter."""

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

PROTOCOL = "rsi/cloudflare-import-protocol-v1.json"
HARNESS = "benchmarks/rsi_cloudflare_import.py"
INVALID = {"grouped", "multiple-accounts", "partial-errors", "wrong-window"}


def fixture(name):
    window = {"start": "2026-11-01T00:00:00Z", "end": "2026-11-02T00:00:00Z"}
    if name == "wrong-window":
        window["end"] = window["start"]
    sums = {"requests": 130, "errors": 3, "subrequests": 500}
    if name == "explicit-zero":
        sums = dict.fromkeys(sums, 0)
    if name == "sampled-decimal":
        sums["requests"] = "130.25"
    groups = [dict(sum=sums, quantiles={"cpuTimeP50": 25, "cpuTimeP99": 150})]
    if name == "empty":
        groups = []
    if name == "grouped":
        groups[0]["dimensions"] = {"scriptName": "controlled-private-value"}
    account = dict(accountTag="controlled-private-value", workersInvocationsAdaptive=groups)
    accounts = [account, account] if name == "multiple-accounts" else [account]
    response = dict(errors=[{"message": "controlled-private-value"}] if name == "partial-errors" else None,
                    data={"viewer": {"accounts": accounts}}, extensions={"filter": "controlled-private-value"})
    return dict(version=1, scope="edge-window", account="edge", window=window, response=response), sums


def expected(name, sums):
    if name in INVALID:
        return {"result": "invalid"}
    if name == "billing-unknown":
        return dict(result="unavailable", coverage="partial")
    counts = {key: (str(value) if name != "empty" else None) for key, value in sums.items()}
    return dict(result="inferred", adaptive=True, counts=counts, requests_billed=None,
                cpu_billed=None, coverage="partial")


def evaluate(name, before):
    document, sums = fixture(name)
    target = expected(name, sums)
    if before:
        return dict(expected=target, observed=None)
    with TemporaryDirectory() as directory:
        path = Path(directory) / "cloudflare.json"
        path.write_text(as_json(document))
        args = frugal.cli().parse_args(["import-cloudflare", str(path)])
        try:
            report, code = frugal.run(args)
        except ValueError as error:
            assert "controlled-private-value" not in str(error)
            return dict(expected=target, observed={"result": "invalid"})
    assert code == 0 and report["kind"] == "observability" and report["window"] == document["window"]
    assert "controlled-private-value" not in as_json(report) and "cpuTimeP50" not in as_json(report)
    if name == "billing-unknown":
        needed = dict(version=1, scope=report["scope"], window=report["window"],
                      required={"edge/requests": {"kind": "billing", "unit": "count"}},
                      snapshots=[dict(report, id="analytics")])
        resolved = reconcile(needed)
        observed = dict(result=resolved["meters"]["edge/requests"]["status"], coverage=resolved["coverage"])
    else:
        observed = dict(result=report["evidence"], adaptive=report["sampling"] == "adaptive",
                        counts={key: item["value"] for key, item in report["estimates"].items()},
                        requests_billed=report["usage"]["edge/requests"]["value"],
                        cpu_billed=report["usage"]["edge/cpu_ms"]["value"], coverage=report["coverage"])
    return dict(expected=target, observed=observed)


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
    names = load(ROOT / PROTOCOL)["suites"]["cloudflare-offline-import"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name, args.baseline_only) for name in names}
    passed = None if args.baseline_only else all(as_json(row["observed"]) == as_json(row["expected"]) for row in rows.values())
    print(as_json(dict(version=1, suite="cloudflare-offline-import", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
