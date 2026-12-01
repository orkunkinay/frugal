"""Check exact break-even decisions under different Decimal callers."""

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
from scripts.rsi import net_value

SUITE = "net-value-precision"
PROTOCOL = "rsi/net-precision-protocol-v1.json"
HARNESS = "benchmarks/rsi_net_precision.py"
CONTEXTS = {
    "standard": Context(prec=28),
    "tight": Context(prec=6, rounding=ROUND_DOWN),
    "restricted": Context(prec=6, rounding=ROUND_DOWN, Emin=-6, Emax=6, traps=[Inexact, Overflow]),
}


def fixture(name):
    def bounds(value, high=None):
        return dict(low=value, high=value if high is None else high)

    before, after, burden = bounds(18, 25), bounds(6, 8), bounds(1, 3)
    overhead = dict.fromkeys(("operating", "experiment", "implementation", "maintenance"), burden)
    if name in {"positive-cent", "negative-cent", "missing-overhead"}:
        before = bounds("1000000.15" if name == "negative-cent" else "1000000.17")
        after = bounds(0)
        overhead = dict.fromkeys(overhead, bounds("250000.04"))
        if name == "missing-overhead":
            overhead["maintenance"] = None
    if name in {"large-valid", "large-invalid", "micro-margin", "threshold-zero", "gross-negative"}:
        after = bounds(0)
        overhead = dict.fromkeys(overhead, bounds(0))
    if name == "large-valid":
        before = bounds("10000000000000000000000000000.01")
        overhead["operating"] = bounds("10000000000000000000000000000")
    if name == "large-invalid":
        before = bounds("1000000000000000000000000000000.01")
    if name == "micro-margin":
        before = bounds("1.000000000000000000000000000001")
        overhead["implementation"] = bounds(1)
    if name == "threshold-zero":
        before, after = bounds(15), bounds(9)
        overhead["operating"], overhead["experiment"] = bounds(4), bounds(2)
    if name == "gross-negative":
        before, after = bounds(2, 3), bounds(4, 6)
    return dict(version=1, kind="projected", currency="USD", scope="fixture", period="month",
                baseline=before, candidate=after, overhead=overhead)


def amount(value):
    result = format(value, "f")
    return result.rstrip("0").rstrip(".") if "." in result else result


def evaluate(name, context):
    try:
        with localcontext(context):
            result = net_value(fixture(name))
    except (ValueError, DecimalException) as error:
        return dict(values=[type(error).__name__, None, None, None], digest=None)
    intervals = [[amount(value["low"]), amount(value["high"])] if value is not None else None
                 for value in (result["gross"], result["overhead"], result["net"])]
    return dict(values=[result["decision"], *intervals],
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
    rows = {name: {key: evaluate(name, context) for key, context in CONTEXTS.items()}
            for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        reference = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(all(value["values"] == contract["expected"][name] and value["digest"] == row["standard"]["digest"]
                         for value in row.values())
                     and (name not in contract["unchanged"] or row["standard"]["digest"] ==
                          reference[name]["standard"]["digest"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
