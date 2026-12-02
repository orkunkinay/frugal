"""Test the cost of crossing a cacheability threshold at matched inference work."""

from fractions import Fraction
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.comparison import compare_workloads

SUITE = "prompt-shortening-under-cache-threshold"
PROTOCOL = "rsi/prompt-shortening-protocol-v1.json"
HARNESS = "benchmarks/rsi_prompt_shortening.py"
TARIFF = dict(currency="USD", fixed=0, retrieved="2026-12-02", sources=["synthetic price fixture"], meters={
    meter: dict(unit="tokens", tiers=[dict(up_to=None, price=rate, per=1000)]) for meter, rate in
    {"uncached_input_tokens": 2, "cache_read_tokens": ".2", "cache_write_tokens": 3, "output_tokens": 4}.items()
})


def fixture(name):
    old, new, total, floor, initial, changed = 1024, 900, 20, 1024, 1, 1
    date, after = "2026-12-02", None
    if name == "fragmented":
        initial = changed = total
    elif name == "one-off":
        total = 1
    elif name == "stays-cacheable":
        old, new, total = 2048, 1536, 12
    elif name == "both-uncached":
        old, total = 1000, 10
    elif name == "equal-delta":
        old, new, total, floor = 1000, 800, 2, 1000
    elif name == "shortened-restarts":
        old, new, changed = 1152, 1024, 6
    elif name == "missing-usage":
        old, new, changed = 2048, 1280, None
    elif name == "stale":
        date = "2027-12-02"
    elif name == "mismatched-demand":
        after = total - 1
    return (old, total, floor, initial), (new, total if after is None else after, floor, changed), date


def model(prefix, requests, floor, writes):
    eligible = prefix >= floor
    variables = {name: dict(value=value, evidence="assumed", source="synthetic input")
                 for name, value in dict(prefix=prefix, requests=requests, writes=writes).items()}
    expressions = {"uncached_input_tokens": "requests * 50" + ("" if eligible else " + requests * prefix"),
                   "cache_read_tokens": "(requests - writes) * prefix" if eligible else "0",
                   "cache_write_tokens": "writes * prefix" if eligible else "0",
                   "output_tokens": "requests * 20"}
    terms = [dict(meter="chat/" + meter, expression=expression, unit="tokens", source="synthetic replay")
             for meter, expression in expressions.items()]
    return dict(version=1, scope="same-text-rate-class", workload="same-text-task", currency="USD",
                coverage="complete", accounts={"chat": "fixture"}, variables=variables, terms=terms,
                metrics={"requests": dict(unit="count", expression="requests"),
                         "generated": dict(unit="tokens", expression="requests * 20")})


def expected(prefix, requests, floor, writes):
    if prefix >= floor and writes is None:
        return None
    fixed_suffix_and_output = Fraction(requests * (2 * 50 + 4 * 20), 1000)
    if prefix < floor:
        return fixed_suffix_and_output + Fraction(2 * requests * prefix, 1000)
    return fixed_suffix_and_output + Fraction(prefix * (15 * writes + requests - writes), 5000)


def rational(value):
    return None if value is None else str(Fraction(value))


def evaluate(name):
    first, second, date = fixture(name)
    try:
        result = compare_workloads(model(*first), model(*second), {"fixture": TARIFF},
                                   ["requests", "generated"], date)["scenarios"]["expected"]
    except ValueError as error:
        return dict(error=str(error), correct=name == "mismatched-demand")
    baseline, candidate = result["baseline"]["total"], result["candidate"]["total"]
    known = name != "stale"
    return dict(baseline=rational(baseline), candidate=rational(candidate), delta=rational(result["delta"]),
                direction=result["direction"], correct=(
                    rational(baseline) == rational(expected(*first) if known else None) and
                    rational(candidate) == rational(expected(*second) if known else None)))


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    names = contract["comparable"]
    return (rows == baseline and all(row["correct"] is True for row in rows.values())
            and all(rows[name]["direction"] in {"same", "lower"} for name in names)
            and any(rows[name]["direction"] == "lower" for name in names)
            and all(rows[name]["direction"] == "unknown" for name in ("missing-usage", "stale")))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
