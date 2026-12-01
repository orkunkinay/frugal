"""Measure pricing work spent on non-billable sensitivity changes."""

import argparse
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter, perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cost import quote
from engine.data import as_json, load
from engine.model import simulate

PROTOCOL = "rsi/sensitivity-effort-protocol-v1.json"
HARNESS = "benchmarks/rsi_sensitivity_effort.py"
EXPECTED_QUOTES = {
    "unbilled-metrics": 1, "mixed-meters": 3, "decimal-scale": 3, "identical-endpoint": 2,
    "unknown-price": 1, "stale-price": 1, "named-scenarios": 3, "sensitivity-off": 1,
}


def fixture(name):
    remaining = 9 if name == "unbilled-metrics" else 1
    variables = {f"v{i}": {"value": 2, "source": "fixture", "evidence": "assumed", "sensitivity": [1, 3]}
                 for i in range(remaining)}
    terms = [dict(meter="app/reads", unit="count", source="fixture", expression="5")]
    if name in {"mixed-meters", "decimal-scale", "identical-endpoint"}:
        center, span = 5, [1, 30]
        if name == "decimal-scale":
            center, span = "5.00", ["5.0", "5.000"]
            variables = {}
        if name == "identical-endpoint":
            span = [5, 10]
            variables = {}
        variables["requests"] = dict(value=center, source="fixture", evidence="assumed", sensitivity=span)
        terms[0]["expression"] = "requests"
    document = dict(version=1, scope="fixture", currency="USD", coverage="complete",
                    accounts={"app": "tariff"}, variables=variables, terms=terms)
    context = [key for key in variables if key.startswith("v")]
    if context:
        document["metrics"] = {"latency": {"unit": "ms", "expression": "+".join(context)}}
    if name == "unknown-price":
        document["required_meters"] = {"app/cache": "count"}
    if name == "named-scenarios":
        document["scenarios"] = {"fast": {"v0": 1}, "slow": {"v0": 3}}
    profiles = {"tariff": dict(fixed=1, currency="USD", retrieved="2026-11-30",
                               sources=["frozen fixture"], meters={"reads": dict(
                                   unit="count", tiers=[dict(up_to=10, price=".25"), dict(up_to=None, price=".50")])})}
    return document, profiles, "2027-12-01" if name == "stale-price" else "2026-11-30"


def run(name):
    args = fixture(name)
    with patch("engine.model.quote", wraps=quote) as instrument:
        report = simulate(*args, sensitivity=name != "sensitivity-off")
    digest = hashlib.sha256(as_json(report).encode()).hexdigest()
    samples = []
    for _ in range(11):
        start = perf_counter_ns()
        simulate(*args, sensitivity=name != "sensitivity-off")
        samples.append(round((perf_counter_ns() - start) / 1000, 1))
    independent = True
    if name == "named-scenarios":
        report["scenarios"]["fast"]["pricing"]["unknown"].append("changed-control")
        independent = "changed-control" not in report["scenarios"]["slow"]["pricing"]["unknown"]
    return dict(quotes=instrument.call_count, expected_quotes=EXPECTED_QUOTES[name], digest=digest,
                independent=independent, samples_us=samples, median_us=median(samples))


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
    names = load(ROOT / PROTOCOL)["suites"]["sensitivity-quote-effort"]["scenarios"]
    started = perf_counter()
    rows = {name: run(name) for name in names}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / "rsi/evidence/sensitivity-quote-effort-baseline.json")["rows"]
        passed = all(row["quotes"] == row["expected_quotes"] and row["digest"] == prior[name]["digest"]
                     and row["independent"] is True for name, row in rows.items())
    print(as_json(dict(version=1, suite="sensitivity-quote-effort", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
