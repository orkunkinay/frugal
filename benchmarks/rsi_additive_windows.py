"""Evaluate composition of explicit additive billing meter fragments."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.reconciliation import reconcile

PROTOCOL = "rsi/additive-windows-protocol-v1.json"
HARNESS = "benchmarks/rsi_additive_windows.py"


def period(start, end):
    return dict(start=f"2026-11-{start:02}T00:00:00Z", end=f"2026-11-{end:02}T00:00:00Z")


def fragment(name, start, end, value, scope="test", unit="count", complete=True):
    value = dict(id=name, kind="billing", window=period(start, end), scope=scope,
                 usage={"app/reads": {"unit": unit, "value": value}})
    if complete is not None:
        value["complete"] = complete
    return value


def fixture(name):
    required = dict(kind="billing", unit="count")
    if name != "exact-only":
        required["aggregation"] = "sum"
    a = fragment("a", 2, 3, 0)
    b = fragment("b", 3, 4, "2.5")
    c = fragment("c", 4, 5, "7.75")
    status, amount, exclusions = "incomplete-window", None, {}
    scenarios = {
        "shuffled-complete": [c, a, b],
        "exact-only": [c, a, b],
        "gap": [a, c],
        "overlap": [a, fragment("b", 2, 4, "2.5"), c],
        "duplicate": [a, b, c, fragment("d", 3, 4, "2.5")],
        "provisional": [a, fragment("b", 3, 4, "2.5", complete=False), c],
        "unconfirmed": [a, fragment("b", 3, 4, "2.5", complete=None), c],
        "incompatible-unit": [fragment("b", 2, 5, "2.5", unit="MB")],
        "outside-target": [fragment("a", 1, 3, 0), b, c],
        "other-scope": [a, fragment("b", 3, 4, "2.5", scope="other"), c],
    }
    if name == "shuffled-complete":
        status, amount = "matched", "10.25"
    elif name == "exact-only":
        status, exclusions = "unavailable", {key: "window" for key in "abc"}
    elif name in {"overlap", "duplicate"}:
        status = "conflict"
    elif name in {"provisional", "unconfirmed"}:
        exclusions = {"b": "unfinalized"}
    elif name == "incompatible-unit":
        status, exclusions = "incompatible-unit", {"b": "unit"}
    elif name == "outside-target":
        exclusions = {"a": "window"}
    elif name == "other-scope":
        exclusions = {"b": "scope"}
    return dict(version=1, scope="test", window=period(2, 5), required={"app/reads": required},
                snapshots=scenarios[name]), dict(status=status, value=amount, excluded=exclusions,
                                                coverage="complete" if status == "matched" else "partial")


def evaluate(name):
    document, expected = fixture(name)
    report = reconcile(document)
    meter = report["meters"]["app/reads"]
    observed = {key: meter[key] for key in ("status", "value", "excluded")}
    observed["coverage"] = report["coverage"]
    return dict(expected=expected, observed=observed)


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
    names = load(ROOT / PROTOCOL)["suites"]["additive-windows"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name) for name in names}
    passed = None if args.baseline_only else all(as_json(row["observed"]) == as_json(row["expected"]) for row in rows.values())
    print(as_json(dict(version=1, suite="additive-windows", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
