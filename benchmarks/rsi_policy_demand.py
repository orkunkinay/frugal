"""Check resource regression decisions when workload IDs conceal different demand."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.measurement import measurement
from engine.policy import check

PROTOCOL = "rsi/policy-demand-protocol-v1.json"
HARNESS = "benchmarks/rsi_policy_demand.py"


def sample(demand, origin, cost=None, unit="count"):
    usage = {"origin": {"value": origin, "unit": "MB"}}
    if demand is not None:
        usage["requests"] = {"value": demand, "unit": unit}
    snapshot = dict(version=1, scope="test", workload="replay-a", source="frozen fixture",
                    coverage="complete", usage=usage)
    if cost is not None:
        snapshot["cost"] = {"value": cost, "currency": "USD"}
    return measurement(snapshot)


def fixture(name):
    before = sample(100, 100, 4)
    candidate = sample(100, 80, 3)
    use_cost = name in {"from-zero", "unknown-cost"}
    key, unit = ("cost", "USD") if use_cost else ("origin", "MB")
    policy = dict(version=1, scope="test", constraints=[
        dict(id="cap", metric="origin", unit="MB", op="max", limit=200),
        dict(id="growth", metric=key, unit=unit, op="max_growth_percent", limit=5)])
    if name != "legacy":
        policy["match"] = {"requests": "count"}
    if name in {"lower-traffic", "legacy"}:
        candidate = sample(50, 80, 3)
    if name == "unit-mismatch":
        candidate = sample(100, 80, 3, "sessions")
    if name == "missing-counter":
        candidate = sample(None, 80, 3)
    if name == "absent-baseline":
        before = None
    if use_cost:
        before = sample(100, 100, 0 if name == "from-zero" else None)
    return policy, candidate, before


EXPECTED = {
    "matched": ("pass", "matched"),
    "lower-traffic": ("unmatched-workload", "different"),
    "unit-mismatch": ("unknown-workload", "unknown"),
    "missing-counter": ("unknown-workload", "unknown"),
    "absent-baseline": ("unknown-workload", "unknown"),
    "from-zero": ("growth-from-zero", "matched"),
    "unknown-cost": ("unknown", "matched"),
    "legacy": ("pass", None),
}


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
    names = load(ROOT / PROTOCOL)["suites"]["policy-demand-match"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        result = check(*fixture(name), as_of="2026-11-30")
        cap, growth = result["checks"]
        outcome = dict(cap=cap["status"], growth=growth["status"], result=growth["result"],
                       demand=result.get("match", {}).get("requests", {}).get("status"), pass_=result["pass_"])
        status, matched = EXPECTED[name]
        expected = dict(cap="pass", growth=status, demand=matched, pass_=status == "pass",
                        result=-20 if status == "pass" else None)
        rows[name] = dict(observed=outcome, expected=expected)
    passed = None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values())
    print(as_json(dict(version=1, suite="policy-demand-match", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
