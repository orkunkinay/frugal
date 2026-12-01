"""Verify policy decisions at boundaries hidden by report rounding."""

import argparse
from decimal import Context, DecimalException, Inexact, Overflow, ROUND_DOWN, localcontext
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.policy import check

SUITE = "exact-policy-boundary"
PROTOCOL = "rsi/policy-precision-protocol-v1.json"
HARNESS = "benchmarks/rsi_policy_precision.py"
BASE = 10**29
ABOVE = f"{BASE}.{'0' * 29}1"
BELOW = f"{BASE - 1}.{'9' * 30}"
GROWTH = f"{BASE * 101 // 100}.{'0' * 29}1"
DAY = "2026-12-01"


def fixture(name):
    def sample(value, count=BASE):
        return dict(kind="measured", scope="fixture", workload="equal-visits", coverage="complete",
                    usage={"origin": dict(unit="bytes", value=value), "sessions": dict(unit="count", value=count)})

    rule = dict(id="limit", metric="origin", unit="bytes", op="max", limit=1,
                per={"metric": "sessions", "unit": "count"})
    policy = dict(version=1, scope="fixture", constraints=[rule])
    candidate, baseline = sample(ABOVE), sample(BASE)
    if name == "per-min":
        candidate = sample(BELOW)
        rule["op"] = "min"
    if name == "equal-per":
        candidate = sample(BASE)
    if name == "per-increase":
        rule.update(op="max_increase", limit=0)
    if name in {"growth", "growth-from-zero", "reserve"}:
        rule.pop("per")
        if name == "reserve":
            candidate = sample(BASE)
            rule.update(limit=BASE, reserve="1e-30")
        else:
            rule["op"] = "max_growth_percent"
            candidate = sample(GROWTH)
            if name == "growth-from-zero":
                baseline = sample(0)
    if name in {"strict-exception", "within-exception"}:
        rule["limit"] = ".99"
        policy["exceptions"] = {"limit": dict(bound=1, reason="isolated fixture", approval="review-1", expires=DAY)}
        if name == "within-exception":
            candidate = sample(BASE)
    if name == "unknown-denominator":
        candidate = sample(ABOVE, 0)
    if name == "stale-cost":
        rule.update(metric="cost", unit="USD")
        candidate["pricing"] = dict(currency="USD", stale=["web"], modeled_total=ABOVE)
    if name == "ordinary":
        candidate = sample(91, 3)
        rule["limit"] = 31
    return policy, candidate, baseline


def evaluate(name, context):
    try:
        with localcontext(context):
            observed = check(*fixture(name), as_of=DAY)
    except DecimalException as error:
        return dict(state=[type(error).__name__, None, None], displayed=None, digest=None)
    original = hashlib.sha256(as_json(observed).encode()).hexdigest()
    row, = observed["checks"]
    state = [row.pop("status"), row.pop("approval"), observed.pop("pass_")]
    return dict(state=state, displayed=hashlib.sha256(as_json(observed).encode()).hexdigest(), digest=original)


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
    restrictive = Context(prec=6, rounding=ROUND_DOWN, Emin=-6, Emax=6, traps=[Inexact, Overflow])
    rows = {name: {"ordinary": evaluate(name, Context(prec=28)), "restricted": evaluate(name, restrictive)}
            for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["ordinary"] == row["restricted"]
                     and row["ordinary"]["state"] == contract["expected"][name]
                     and row["ordinary"]["displayed"] == prior[name]["ordinary"]["displayed"]
                     and (name not in contract["unchanged"] or row["ordinary"]["digest"] ==
                          prior[name]["ordinary"]["digest"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
