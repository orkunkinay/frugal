"""Verify time-window comparability in policies over measured workloads."""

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

PROTOCOL = "rsi/policy-window-protocol-v1.json"
HARNESS = "benchmarks/rsi_policy_window.py"


def sample(day, end, amount, demand=100, include=True):
    result = dict(version=1, scope="meter", workload="matched", source="fixture",
                  usage={"origin": {"unit": "MB", "value": amount}, "requests": {"unit": "count", "value": demand}})
    if include:
        result["window"] = {"start": f"2026-11-{day:02}T00:00:00Z", "end": end}
    return result


def evaluate(name):
    mode = "exact" if name in {"equal-exact", "shifted-exact"} else "duration"
    policy = dict(version=1, scope="meter", constraints=[
        dict(id="absolute", metric="origin", unit="MB", op="max", limit=120),
        dict(id="regression", metric="origin", unit="MB", op="max_increase", limit=0)])
    if name != "legacy":
        policy["match_window"] = mode
    if name == "demand-mismatch":
        policy["match"] = {"requests": "count"}
    start, end = (1, "2026-11-02T00:00:00Z") if name == "equal-exact" else (8, "2026-11-09T00:00:00Z")
    if name in {"short-window", "legacy"}:
        end = "2026-11-08T12:00:00Z"
    if name == "invalid-window":
        end = "2026-11-07T00:00:00Z"
    try:
        before = None if name == "missing-baseline" else measurement(sample(1, "2026-11-02T00:00:00Z", 100))
        after = measurement(sample(start, end, 80, 80 if name == "demand-mismatch" else 100, name != "missing-window"))
        if name == "projected":
            after["kind"] = before["kind"] = "projected"
        result = check(policy, after, before, "2026-11-10")
    except ValueError:
        return dict(invalid=True)
    return dict(cap=result["checks"][0]["status"], growth=result["checks"][1]["status"],
                window=result.get("window_match", {}).get("status"), passed=result["pass_"])


def expected(name):
    if name in {"invalid-window", "projected"}:
        return dict(invalid=True)
    if name in {"short-window", "shifted-exact"}:
        return dict(cap="pass", growth="window-mismatch", window="different", passed=False)
    if name in {"missing-window", "missing-baseline"}:
        return dict(cap="pass", growth="unknown-window", window="unknown", passed=False)
    if name == "demand-mismatch":
        return dict(cap="pass", growth="unmatched-workload", window="matched", passed=False)
    return dict(cap="pass", growth="pass", window=None if name == "legacy" else "matched", passed=True)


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
    names = load(ROOT / PROTOCOL)["suites"]["measured-window-match"]["scenarios"]
    started = perf_counter()
    rows = {name: dict(observed=evaluate(name), expected=expected(name)) for name in names}
    print(as_json(dict(version=1, suite="measured-window-match", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values()))))


if __name__ == "__main__":
    main()
