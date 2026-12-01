"""Check exact planning budgets and rankings across decimal contexts."""

import argparse
from decimal import Context, DecimalException, Inexact, Overflow, ROUND_DOWN, localcontext
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter, perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts.rsi import plan

SUITE = "exact-planning-order"
PROTOCOL = "rsi/plan-precision-protocol-v1.json"
HARNESS = "benchmarks/rsi_plan_precision.py"
CONTEXTS = {
    "ordinary": Context(prec=28),
    "tight": Context(prec=6, rounding=ROUND_DOWN),
    "restricted": Context(prec=6, Emax=6, Emin=-6, traps=[Inexact, Overflow]),
}
TINY = "0.000000000000000000000000000001"
HUGE = "1e30"
JUST_UNDER = "999999999999999999999999999999.999999999999999999999999999999"


def experiment(impact, seconds, tokens=1, **settings):
    estimate = dict(impact_usd=impact, seconds=seconds, tokens=tokens,
                    generalisability=1, confidence=1, information_usd=0, effort_usd=0,
                    implementation_usd=0, risk_usd=0, risk="low", experiment_usd=0)
    estimate.update(settings)
    return dict(status="queued", estimate=estimate, hypothesis="Check fixture budget")


def fixture(name):
    hypotheses = {"a": experiment(10, 6), "b": experiment(8, 5), "c": experiment(8, 5)}
    seconds, tokens, limit = 10, 10, 2
    if name == "tiny-savings":
        hypotheses = {"a": experiment("1.000000000000000000000000000001", 1, effort_usd=1)}
    if name == "three-factors":
        hypotheses = {"a": experiment(TINY, 1, confidence=TINY, generalisability=TINY)}
    if name == "fractional-seconds":
        hypotheses = {"a": experiment(2, 1000000), "b": experiment(1, ".0102")}
        seconds = "1000000.0101"
    if name == "fractional-tokens":
        hypotheses = {"a": experiment(2, 1, 1000000), "b": experiment(1, 1, ".0102")}
        tokens = "1000000.0101"
    if name in {"close-density", "exact-density-tie"}:
        hypotheses = {f"filler-{index}": experiment(".01", 10) for index in range(12)}
        if name == "close-density":
            hypotheses = {key: experiment(".01", HUGE) for key in hypotheses}
            hypotheses.update(a=experiment(32, HUGE), z=experiment(32, JUST_UNDER))
            seconds = HUGE
        else:
            hypotheses.update(a=experiment(10, 5), z=experiment(12, 6))
        limit = 1
    if name == "paid-and-high-risk":
        hypotheses = dict(paid=experiment(7, 1, experiment_usd=1), high=experiment(7, 1, risk="high"))
    return dict(version=1, hypotheses=hypotheses), seconds, tokens, limit


def canonical(value):
    text = format(value, "f")
    return text.rstrip("0").rstrip(".") if "." in text else text


def evaluate(name, context):
    args = fixture(name)
    times = []
    try:
        for _ in range(9 if name == "ordinary" else 1):
            with localcontext(context):
                started = perf_counter_ns()
                result = plan(*args)
                times.append(round((perf_counter_ns() - started) / 1000, 1))
    except (ValueError, DecimalException) as error:
        return dict(values=[type(error).__name__, None, None, None], digest=None, median_us=None)
    selected = [[row["id"], canonical(row["estimated_value_usd"])] for row in result["choices"]]
    quantities = [canonical(result[key]) for key in ("remaining_seconds", "remaining_tokens")]
    return dict(values=[selected, quantities, result["selection"], result["stop"]],
                digest=hashlib.sha256(as_json(result).encode()).hexdigest(), median_us=median(times))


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
    rows = {name: {key: evaluate(name, context) for key, context in CONTEXTS.items()}
            for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(all(result["values"] == contract["expected"][name]
                         and result["digest"] == row["ordinary"]["digest"] for result in row.values())
                     and (name not in contract["unchanged"] or row["ordinary"]["digest"] ==
                          prior[name]["ordinary"]["digest"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
