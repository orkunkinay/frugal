"""Replay a priced policy and a dated exception across local midnight."""

import argparse
from datetime import date
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts import frugal

SUITE = "policy-clock"
PROTOCOL = "rsi/policy-clock-protocol-v1.json"
HARNESS = "benchmarks/rsi_policy_clock.py"
EARLY = date(2026, 12, 1)
LATE = date(2026, 12, 2)


class DateType(type):
    def __instancecheck__(cls, value):
        return isinstance(value, date)


def run(name, transition):
    reads = 0

    class Clock(metaclass=DateType):
        @staticmethod
        def today():
            nonlocal reads
            reads += 1
            return LATE if name == "already-stale" or (transition and reads > 1) else EARLY

    profiles = {"tariff": dict(currency="USD", fixed=0, retrieved="2026-11-30", valid_days=1,
                               sources=["fixture"], meters={"reads": dict(unit="count", tiers=[
                                   dict(up_to=None, price=1)])})}
    sample = dict(version=1, scope="fixture", workload="visits", currency="USD", coverage="complete",
                  accounts={"app": "tariff"}, terms=[dict(meter="app/reads", unit="count", source="fixture",
                                                         expression="6")])
    rule = dict(id="total", metric="cost", unit="USD", op="max_increase", limit=0)
    policy = dict(version=1, scope="fixture", constraints=[rule])
    measured = name == "measured"
    if measured:
        sample = dict(version=1, scope="fixture", workload="visits", source="fixture",
                      usage={"app/reads": dict(unit="count", value=6)})
    if name in {"usage-only", "measured"}:
        rule.update(metric="app/reads", unit="count")
    if name in {"exception-deadline", "explicit-exception"}:
        profiles["tariff"]["valid_days"] = 90
        rule.update(op="max", limit=4)
        policy["exceptions"] = {"total": dict(reason="fixture", approval="review-1", expires=EARLY.isoformat(),
                                             bound=7)}
    with TemporaryDirectory() as location:
        folder = Path(location)
        candidate, baseline, rules = (folder / (field + ".json") for field in ("candidate", "baseline", "rules"))
        candidate.write_text(as_json(sample))
        baseline.write_text(as_json(sample))
        rules.write_text(as_json(policy))
        options = ["--as-of", EARLY.isoformat()] if name == "explicit-exception" else []
        if name != "exception-deadline":
            options.extend(("--baseline", str(baseline)))
        args = frugal.cli().parse_args(["check", str(rules), str(candidate), "--kind",
                                       "measured" if measured else "projected", *options])
        with (patch("engine.cost.date", Clock), patch("engine.policy.date", Clock),
              patch("scripts.frugal.pricing_profiles", return_value=profiles)):
            result, code = frugal.run(args)
    return dict(reads=reads, code=code, status=result["checks"][0]["status"],
                digest=hashlib.sha256(as_json(result).encode()).hexdigest())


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
    rows = {key: dict(run(key, True), stable_digest=run(key, False)["digest"]) for key in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["digest"] == row["stable_digest"] == baseline[key]["stable_digest"]
                     and row["reads"] == contract["reads"][key] and row["status"] == contract["status"][key]
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
