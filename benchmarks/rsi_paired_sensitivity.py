"""Check whether single-factor projections miss joint usage or price changes."""

import argparse
import hashlib
from decimal import Decimal
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cost import quote
from engine.data import as_json, load
from engine.model import simulate

SUITE = "paired-sensitivity-interactions"
PROTOCOL = "rsi/paired-sensitivity-protocol-v1.json"
HARNESS = "benchmarks/rsi_paired_sensitivity.py"


def fixture(name):
    variables = {variable: dict(value=2, sensitivity=[1, 3], evidence="assumed", source="frozen input")
                 for variable in ("a", "b")}
    pricing = dict(unit="count", tiers=[dict(up_to=None, price=2)])
    document = dict(version=1, scope="fixture", currency="USD", accounts={"app": "tariff"},
                    coverage="complete", variables=variables,
                    terms=[dict(meter="app/reads", expression="a * b", unit="count", source="frozen input")],
                    interaction_pairs=[["a", "b"]])
    if name == "negative":
        document["terms"][0]["expression"] = "a * (4 - b)"
    elif name in {"allowance", "tier"}:
        document["terms"][0]["expression"] = "a + b"
        if name == "allowance":
            pricing["included"] = 4
        else:
            pricing["tiers"] = [dict(up_to=4, price=1), dict(up_to=None, price=3)]
    elif name == "unbilled":
        document["terms"][0]["expression"] = "5"
        document["metrics"] = {"latency": dict(expression="a * b", unit="ms")}
        for index in range(7):
            variable = f"extra_{index}"
            variables[variable] = dict(variables["a"])
            document["interaction_pairs"].append(["a", variable])
    elif name == "unknown":
        variables["hidden"] = dict(value=None, evidence="inferred", source="unknown rate")
        document["terms"][0]["expression"] = "a * b * hidden"
    elif name == "partial":
        document["coverage"] = "partial"
    elif name == "flat-axis":
        variables["a"]["sensitivity"] = [2, 2]
    elif name == "ordinary":
        del document["interaction_pairs"]
    elif name == "duplicate":
        document["interaction_pairs"].append(["b", "a"])
    elif name == "undeclared":
        document["interaction_pairs"] = [["a", "unknown"]]
    elif name == "self-pair":
        document["interaction_pairs"] = [["a", "a"]]
    elif name == "bound":
        document["interaction_pairs"] *= 9
    profiles = {"tariff": dict(currency="USD", retrieved="2026-11-30", sources=["frozen input"], fixed=3,
                              meters={"reads": pricing})}
    return document, None if name == "unpriced" else profiles, "2027-12-01" if name == "stale" else "2026-11-30"


def decimal_text(value):
    if value is None:
        return None
    return format(Decimal(value).normalize(), "f") if value else "0"


def measure(name, baseline):
    document, profiles, as_of = fixture(name)
    if baseline:
        document.pop("interaction_pairs", None)
    with patch("engine.model.quote", wraps=quote) as priced:
        try:
            result = simulate(document, profiles, as_of, sensitivity=name != "disabled")
        except ValueError as error:
            return dict(digest=None, quotes=priced.call_count, interaction=dict(error=str(error)))
    interactions = result.pop("interactions", None)
    if interactions is not None:
        first = interactions[0]
        assert first["variables"] == ["a", "b"]
        interactions = dict(pairs=len(interactions), usage={key: decimal_text(value)
                                                             for key, value in first["usage_interaction"].items()},
                            cost=decimal_text(first["cost_interaction"]))
    return dict(digest=hashlib.sha256(as_json(result).encode()).hexdigest(),
                quotes=priced.call_count, interaction=interactions)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    rows = {name: measure(name, args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["interaction"] == contract["expected"][key]
                     and row["digest"] == (None if "error" in (row["interaction"] or {}) else baseline[key]["digest"])
                     and row["quotes"] <= baseline[key]["quotes"] + (
                         0 if key in contract["no_extra_quotes"] else 4 * (row["interaction"] or {}).get("pairs", 0))
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
