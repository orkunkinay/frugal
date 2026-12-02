"""Verify event-aware headroom without changing ordinary or end-of-cycle estimates."""

from fractions import Fraction
import hashlib
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_priced_headroom import fixture as priced_fixture
from benchmarks.rsi_unreported_headroom import AS_OF, METER
from engine import measurement
from engine.data import as_json

SUITE = "conditional-reporting-gap-headroom"
PROTOCOL = "rsi/conditional-headroom-protocol-v1.json"
HARNESS = "benchmarks/rsi_conditional_headroom.py"
INPUTS = ("benchmarks/rsi_priced_headroom.py", "benchmarks/rsi_unreported_headroom.py")
BACKGROUND = "site/background"


def fixture(name):
    doc, rates = priced_fixture("partial" if name == "partial" else "rising")
    event = dict(meter=METER, unit="count", start="2026-12-04", end="2026-12-08", rate_per_day=300,
                 source="synthetic scheduled demand")
    doc["events"] = [event]
    key = METER
    if name == "ends-early":
        event.update(start="2026-12-03", end="2026-12-04", rate_per_day=50)
    elif name == "after-horizon":
        event["start"] = doc["headroom_at"]
    elif name == "cycle-end":
        doc["headroom_at"] = doc["end"]
    elif name == "not-billable":
        key = BACKGROUND
        for day, snapshot in enumerate(doc["points"], 1):
            snapshot["usage"][key] = dict(unit="count", value=day * 40)
        event.update(meter=key, rate_per_day=100)
    elif name == "same-rate":
        event["rate_per_day"] = 150
    elif name == "usage-only":
        doc["headroom_cost"] = False
    elif name == "no-headroom":
        del doc["headroom_at"]
        doc["headroom_cost"] = False
    elif name == "no-events":
        del doc["events"]
    elif name == "invalid-overlap":
        doc["events"].append(dict(event, start="2026-12-05"))
    return doc, rates, key


def run_forecast(doc, rates):
    with patch.object(measurement, "quote", wraps=measurement.quote) as counter:
        try:
            report = measurement.forecast(doc, rates, AS_OF)
        except ValueError as problem:
            report = dict(error=str(problem))
        return report, counter.call_count


def evaluate(name):
    doc, prices, key = fixture(name)
    whole, whole_quotes = run_forecast({k: v for k, v in doc.items() if k not in {"headroom_at", "headroom_cost"}}, prices)
    ordinary, ordinary_quotes = run_forecast({k: v for k, v in doc.items() if k != "events"}, prices)
    result, used = run_forecast(doc, prices)
    headroom = result.pop("headroom", None)
    observed = None
    if headroom is not None:
        conditional = headroom.pop("conditional", None)
        cost = headroom.get("cost", {}).pop("conditional", None)
        if conditional is not None:
            events = conditional["events"]
            amount = conditional["usage"][key]["value"]
            observed = [str(Fraction(amount)), None if cost is None or cost["total"] is None else str(Fraction(cost["total"])),
                        events[-1]["end"].isoformat() if events else None, len(events)]
    valid = (result == whole and headroom == (ordinary.get("headroom") if name != "invalid-overlap" else None))
    extra = used - ordinary_quotes - int("events" in doc and name != "invalid-overlap")
    if name == "invalid-overlap":
        valid &= result.get("error") == "event windows for a meter must not overlap"
        extra = used - whole_quotes
    return dict(raw=hashlib.sha256(as_json(whole).encode()).hexdigest(), correct=valid, observed=observed, extra=extra)


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(row["correct"] is True and row["raw"] == baseline[key]["raw"]
               and row["observed"] == contract["targets"].get(key) and row["extra"] == contract["extra_quotes"][key]
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
