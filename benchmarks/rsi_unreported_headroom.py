"""Validate allowance estimates during the reporting gap without extra pricing work."""

from decimal import localcontext
from fractions import Fraction
import hashlib
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine import measurement
from engine.data import as_json

SUITE = "unreported-allowance-headroom"
PROTOCOL = "rsi/unreported-headroom-protocol-v1.json"
HARNESS = "benchmarks/rsi_unreported_headroom.py"
METER = "site/requests"
AS_OF = "2026-12-06"


def reading(through, value, *, meter=METER, complete=True):
    return dict(through=through, complete=complete, usage={meter: dict(unit="count", value=value)})


def fixture(name):
    doc = dict(version=1, scope="synthetic-catalog", source="offline-period-fixture", start="2026-12-01",
               end="2026-12-11", headroom_at="2026-12-05", limits={METER: dict(unit="count", value=650)},
               points=[reading("2026-12-02", 100), reading("2026-12-03", 300)])
    rates = None
    if name == "provisional":
        doc["points"].append(reading("2026-12-04", 0, complete=False))
    elif name == "stale-meter":
        doc["points"][1] = reading("2026-12-03", 300, meter="site/other")
        doc["headroom_at"] = "2026-12-06"
    elif name == "zero":
        for point in doc["points"]:
            point["usage"][METER]["value"] = 0
    elif name == "unknown-limit":
        doc["limits"][METER]["value"] = None
    elif name == "no-limit":
        del doc["limits"]
    elif name == "same-cutoff":
        doc["headroom_at"] = "2026-12-03"
    elif name == "tiny":
        doc.update(points=[reading("2026-12-02", "1e-30")], headroom_at="2026-12-03",
                   limits={METER: dict(unit="count", value="2e-30")})
    elif name == "legacy":
        del doc["headroom_at"]
    elif name == "before":
        doc["headroom_at"] = "2026-12-02"
    elif name == "after":
        doc["headroom_at"] = "2026-12-12"
    if name in {"priced", "events", "before", "after"}:
        doc.update(currency="USD", coverage="complete", accounts={"site": "fixture"},
                   billable_meters={METER: "count"}, budget=15)
        rates = {"fixture": dict(currency="USD", retrieved=AS_OF, sources=["synthetic tariff"], fixed=0,
                                 meters={"requests": dict(unit="count", tiers=[dict(up_to=None, price=".01")])})}
        if name == "events":
            doc["events"] = [dict(meter=METER, unit="count", start="2026-12-04", end="2026-12-07", rate_per_day=800,
                                  source="planned promotion")]
    return doc, rates


def rational(value):
    return None if value is None else str(Fraction(value))


def observe(report):
    amount = report["meters"].get(METER)
    if amount is None:
        return [report["lag_days"]]
    cases = amount["cases"]
    vectors = [None if cases is None else [rational(cases[key][field]) for key in ("low", "expected", "high")]
               for field in ("estimated_usage", "remaining", "excess")]
    return [report["lag_days"], rational(amount["reported_usage"]), rational(amount["reported_remaining"]), *vectors]


def evaluate(name, expected):
    doc, rates = fixture(name)
    base_doc = {key: value for key, value in doc.items() if key != "headroom_at"}
    original = measurement.forecast(base_doc, rates, AS_OF)
    digest = hashlib.sha256(as_json(original).encode()).hexdigest()
    error, target, correct = None, None, False
    with patch.object(measurement, "quote", wraps=measurement.quote) as tracker:
        measurement.forecast(base_doc, rates, AS_OF)
        base_quotes = tracker.call_count
        tracker.reset_mock()
        try:
            with localcontext() as context:
                context.prec = 6
                outcome = measurement.forecast(doc, rates, AS_OF)
        except ValueError as problem:
            error = str(problem)
        else:
            headroom = outcome.pop("headroom", None)
            if headroom is not None:
                target = observe(headroom)
                correct = (target == expected and headroom["kind"] == "projected"
                           and headroom["through"].isoformat() == doc["headroom_at"]
                           and headroom["complete_through"] == original["cycle"]["complete_through"]
                           and all(row["unit"] == doc["limits"][key]["unit"] for key, row in headroom["meters"].items()))
            elif name == "legacy":
                correct = True
            correct &= outcome == original
        quotes = [base_quotes, tracker.call_count]
    return dict(raw=digest, correct=correct, observed=target, error=error, quotes=quotes)


def measure(contract):
    return {name: evaluate(name, contract["targets"].get(name)) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(row["raw"] == baseline[key]["raw"] and (
        row["error"] == contract["errors"][key] and row["quotes"][1] == 0 if key in contract["errors"] else
        row["correct"] is True and row["observed"] == contract["targets"].get(key)
        and row["quotes"][0] == row["quotes"][1] == baseline[key]["quotes"][0]) for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
