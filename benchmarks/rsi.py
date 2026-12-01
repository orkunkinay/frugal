#!/usr/bin/env python3
"""Independent local RSI benchmark. Run from the repository checkout."""

import argparse
from contextlib import contextmanager
from datetime import date, timedelta
from decimal import Decimal
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROTOCOL = ROOT / "rsi/protocol-v1.json"
HARNESS = "benchmarks/rsi.py"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], timeout=15,
                                   stderr=subprocess.PIPE)


def fingerprint(anchor):
    revision = git(ROOT, "rev-parse", "--verify", "--end-of-options", f"{anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in ("rsi/protocol-v1.json", HARNESS):
        pinned = git(ROOT, "show", f"{revision}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("benchmark or acceptance criteria differ from the pinned revision")
        digest.update(pinned)
    return revision, digest.hexdigest()


@contextmanager
def workspace(scenario):
    with tempfile.TemporaryDirectory(prefix="frugal-rsi-fixture-") as directory:
        root = Path(directory)
        git(root, "init", "-q")
        for index in range(180):
            module = root / f"services/team{index // 30}/component{index}"
            module.mkdir(parents=True)
            if scenario == "python-services" or (scenario == "mixed-no-targets" and index % 2):
                (module / "worker.py").write_text("def work(db, items):\n    for i in items:\n        db.execute(i)\n" * 24)
            else:
                (module / "worker.ts").write_text("const work = () => fetch('/data', {cache: 'no-store'});\n" * 24)
        target = root / ("job.py" if scenario == "python-services" else "monitor.ts")
        target.write_text("old = 1\n")
        git(root, "add", ".")
        git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
        if scenario == "python-services":
            target.write_text("def run(db, values):\n    for value in values:\n        db.execute(value)\n")
        elif scenario == "js-monorepo":
            target.write_text("setInterval(() => fetch('/status'), 1000);\n")
        else:
            (root / "README.md").write_text("documentation only\n")
        yield root


def sample_scan(root, *, focused):
    from engine import discovery

    # Alternate treatment order per scenario separately from the timing statistic.
    kwargs = {"focus": True} if focused else {}
    elapsed = []
    reads = []
    observed = None
    for _ in range(5):
        with patch.object(discovery, "read_source", wraps=discovery.read_source) as read:
            started = time.perf_counter()
            output = discovery.scan(root, "HEAD", **kwargs)
            elapsed.append(time.perf_counter() - started)
            reads.append(read.call_count)
        finding_set = output["findings"]
        if observed is not None and observed != finding_set:
            raise ValueError("repeated scan produced unstable findings")
        observed = finding_set
    return dict(finding_set=observed, reads=median(reads),
                raw_ms=[round(1000 * value, 3) for value in elapsed])


def scan_suite(scenarios, *, baseline_only=False):
    rows = {}
    for index, scenario in enumerate(scenarios):
        with workspace(scenario) as root:
            if index % 2 and not baseline_only:
                candidate = sample_scan(root, focused=True)
                baseline = sample_scan(root, focused=False)
            else:
                baseline = sample_scan(root, focused=False)
                candidate = None if baseline_only else sample_scan(root, focused=True)
            findings = baseline.pop("finding_set")
            row = dict(baseline=baseline, baseline_findings=len(findings))
            if candidate is not None:
                row["quality_passed"] = candidate.pop("finding_set") == findings
                row["candidate"] = candidate
                row["passes"] = row["quality_passed"] and candidate["reads"] <= baseline["reads"] / 5
            rows[scenario] = row
    return rows


def forecast_suite(scenarios):
    from engine.measurement import forecast

    workloads = {
        "flat": ([100] * 7, [100] * 3),
        "surge-reverts": ([100] * 6 + [900], [100] * 3),
        "shift-up": ([100] * 4 + [300] * 3, [300] * 3),
        "shift-down": ([300] * 4 + [100] * 3, [100] * 3),
        "weekly": ([180] * 5 + [60] * 2, [180] * 3),
    }
    rows = {}
    for name in scenarios:
        history, future = workloads[name]
        start = date(2026, 11, 1)
        points = [{"through": (start + timedelta(days=day)).isoformat(),
                   "usage": {"transfer": {"unit": "MB", "value": sum(history[:day])}}}
                  for day in range(1, len(history) + 1)]
        report = forecast({"version": 1, "source": "synthetic", "scope": "benchmark",
                           "start": start.isoformat(),
                           "end": (start + timedelta(days=len(history) + len(future))).isoformat(),
                           "points": points})
        current = sum(history)
        baseline = report["projected"]["expected"]["transfer"]["value"] - current
        candidate = Decimal(sum(history[-3:])) * len(future) / 3
        truth = sum(future)
        before, after = abs(baseline - truth), abs(candidate - truth)
        rows[name] = dict(actual=truth, baseline=int(baseline), candidate=int(candidate),
                          baseline_error=int(before), candidate_error=int(after), passes=after <= before)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("diff-scan", "forecast"))
    parser.add_argument("--anchor", required=True, help="previous commit that froze the protocol and harness")
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor, digest = fingerprint(args.anchor)
    protocol = json.loads(PROTOCOL.read_bytes())
    scenarios = protocol["suites"][args.suite]["scenarios"]
    started = time.perf_counter()
    rows = (scan_suite(scenarios, baseline_only=args.baseline_only) if args.suite == "diff-scan"
            else forecast_suite(scenarios))
    result = dict(version=1, protocol_anchor=anchor, protocol_digest=digest, suite=args.suite,
                  candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                  candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                  elapsed_ms=round((time.perf_counter() - started) * 1000), rows=rows,
                  passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
