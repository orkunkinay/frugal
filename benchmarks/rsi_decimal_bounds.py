"""Check exact numeric input limits in restrictive caller contexts."""

import argparse
from decimal import Context, Decimal, DecimalException, Inexact, Overflow, ROUND_DOWN, localcontext
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load, number

SUITE = "decimal-input-bounds"
PROTOCOL = "rsi/decimal-bounds-protocol-v1.json"
HARNESS = "benchmarks/rsi_decimal_bounds.py"
CONTEXTS = {
    "default": Context(prec=28),
    "tight": Context(prec=6, rounding=ROUND_DOWN),
    "restricted": Context(prec=6, rounding=ROUND_DOWN, Emin=-6, Emax=6, traps=[Inexact, Overflow]),
}
CASES = {
    "positive-limit": ("1e30", False),
    "signed-limit": ("-1e30", True),
    "above-limit": ("1000000000000000000000000000000.01", False),
    "signed-outside-limit": ("-1000000000000000000000000000000.01", True),
    "below-limit": (Decimal("999999999999999999999999999999.99"), False),
    "too-fine": ("1e-31", False),
    "zero-too-fine": ("0e-31", False),
    "too-large-exponent": ("1e1000000", False),
    "ordinary": ("12.3400", False),
    "negative-zero": ("-0.00", False),
    "normal-signed": ("-42.5", True),
    "unsigned-negative": ("-42.5", False),
    "nan": ("NaN", True),
    "boolean": (True, False),
    "float": (0.1, False),
}


def evaluate(name, context):
    value, signed = CASES[name]
    try:
        with localcontext(context):
            result = number(value, signed=signed)
    except (ValueError, DecimalException) as error:
        return [type(error).__name__, None]
    return ["accepted", str(result)]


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
        passed = all(all(result == contract["expected"][name] for result in contexts.values())
                     and (name not in contract["unchanged"] or contexts == prior[name])
                     for name, contexts in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
