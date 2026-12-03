"""Hold unrelated billing inputs fixed while testing exact budget observation thresholds."""

from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.budget_observation_threshold import thresholds as legacy_thresholds
from benchmarks.frozen_checked import run
from benchmarks.rsi_budget_observation_threshold import TARGET, brute, generated, inputs
from benchmarks.rsi_bounded_usage_quotes import DATE, PROFILES, document
from engine.data import as_json
from engine import usage_quotes

SUITE = "prepared-budget-reading-thresholds"
PROTOCOL = "rsi/prepared-budget-threshold-protocol-v1.json"
HARNESS = "benchmarks/rsi_budget_threshold_preparation.py"
INPUTS = ("benchmarks/fixtures/budget_observation_threshold.py", "benchmarks/rsi_budget_observation_threshold.py",
          "benchmarks/rsi_bounded_usage_quotes.py")


def named():
    prior = inputs()
    default = PROFILES["scope"]
    untouched = dict(default["meters"]["b"], credit_eligible=False)
    tariffs = dict(PROFILES, second=dict(default, meters=dict(default["meters"], b=untouched)))
    scopes = document((5, None, 2), 31)
    scopes["accounts"].update(team="second", other="scope")
    scopes["usage"]["other/a"] = dict(unit="count", value=7)
    prior["independent-account-credit"] = scopes, tariffs, DATE, 0, 30
    return prior


def measured(candidate, doc, tariffs, target, first, last, date):
    hits = []
    previous = usage_quotes.quote

    def tally(*args, **kwargs):
        hits.append(None)
        return previous(*args, **kwargs)

    preserved = as_json(doc)
    with patch.object(usage_quotes, "quote", tally):
        result = candidate(doc, tariffs, target, first, last, date)
    if preserved != as_json(doc):
        raise ValueError("threshold evaluation mutated its input")
    return dict(thresholds=result["thresholds"], quotes=len(hits), points=result.get("evaluated_readings"))


def measure(contract):
    from engine import usage_quotes

    candidate = getattr(usage_quotes, "prepare_budget_reading_thresholds", None)
    rows = {}
    for name, case in named().items():
        doc, tariffs, date, first, last = case
        reference, _ = brute(*case)
        old = measured(legacy_thresholds, doc, tariffs, TARGET, first, last, date)
        new = measured(candidate, doc, tariffs, TARGET, first, last, date) if candidate else None
        rows[name] = dict(reference=reference, legacy=old, prepared=new)

    def count_prepared(*args):
        return measured(candidate, *args)

    rows["seeded"] = dict(legacy=generated(contract["trials"], legacy_thresholds),
                          prepared=generated(contract["trials"], count_prepared) if candidate else None)
    return rows


def compare(rows, before, contract):
    for name in contract["named"]:
        row, old = rows[name], before[name]
        if not (row["reference"] == row["prepared"]["thresholds"] == row["legacy"]["thresholds"]
                and row["prepared"]["quotes"] == 1 and old["prepared"] is None
                and row["reference"] == old["reference"] and row["legacy"] == old["legacy"]):
            return False
    seed, previous = rows["seeded"], before["seeded"]
    current = seed["prepared"]
    return (rows["large"]["prepared"]["points"] <= contract["large_point_limit"]
            and seed["legacy"] == previous["legacy"] and previous["prepared"] is None
            and current["cases"] == current["matched"] == current["quotes"] == contract["trials"]
            and current["targets"] == seed["legacy"]["targets"]
            and seed["legacy"]["quotes"] - current["quotes"] >= contract["minimum_quote_saving"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
