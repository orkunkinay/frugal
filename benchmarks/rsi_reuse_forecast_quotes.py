"""Compare priced forecast work and independently mutable output across scenarios."""

from datetime import date, timedelta
import hashlib
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine import measurement
from engine.data import as_json

SUITE = "reuse-identical-forecast-quotes"
PROTOCOL = "rsi/reuse-forecast-quotes-protocol-v1.json"
HARNESS = "benchmarks/rsi_reuse_forecast_quotes.py"
AS_OF = "2026-12-10"
START = date(2026, 12, 1)
END = date(2026, 12, 15)


def fixture(name):
    wide = name in {"wide-steady", "wide-distinct"}
    accounts = {f"site{i}": "synthetic" for i in range(8 if wide else 1)}
    meters = {f"m{i}": dict(unit="count", included=120, credit_eligible=True,
                           tiers=[dict(up_to=quota, price=price) for quota, price in
                                  ((100, ".06"), (500, ".04"), (2000, ".02"), (None, ".01"))])
              for i in range(10 if wide else 1)}
    rates = {"synthetic": dict(currency="USD", retrieved=AS_OF, sources=["synthetic tiered tariff"], fixed=1,
                               credit=2, meters=meters)}
    keys = {f"{site}/{meter}": "count" for site in accounts for meter in meters}
    usage = 0
    points = []
    for i, rate in enumerate((70, 120, 100, 80) if name == "wide-distinct" else (50, 50, 50, 50), 1):
        usage += rate
        points.append(dict(through=(START + timedelta(days=i)).isoformat(),
                           usage={key: dict(unit=unit, value=usage) for key, unit in keys.items()}))
    doc = dict(version=1, start=START.isoformat(), end=END.isoformat(), scope="fixtures", source="controlled daily history",
               points=points, coverage="complete", accounts=accounts, billable_meters=keys, currency="USD")
    if name in {"same-rate-event", "changed-event"}:
        doc["events"] = [dict(meter="site0/m0", unit="count", start="2026-12-09", end="2026-12-11",
                              rate_per_day=50 if name == "same-rate-event" else 500, source="controlled schedule")]
    elif name == "missing-meter":
        keys["site0/missing"] = "GB"
    elif name == "unit-mismatch":
        keys["site0/m0"] = "GB"
    elif name == "budget-crossing":
        doc["budget"] = 5
    elif name == "headroom":
        doc.update(headroom_at=doc["end"], headroom_cost=True)
    elif name == "unpriced":
        rates = None
    elif name == "stale":
        rates["synthetic"]["retrieved"] = "2025-12-10"
    return doc, rates


def evaluate(doc, rates):
    try:
        return measurement.forecast(doc, rates, AS_OF)
    except ValueError as error:
        return dict(error=str(error))


def independent(report):
    bills = report.get("pricing", {})
    if not bills:
        return True
    first = bills["low"]
    other = [bills["high"], bills["expected"]]
    if "conditional" in report:
        other.append(report["conditional"]["pricing"])
    prior = [as_json(item) for item in other]
    first["unknown"].append("test")
    first["stale"].append("test")
    account = first["accounts"]["site0"]
    account["meters"]["m0"]["cost"] = "isolated marker"
    account["meters"]["untracked"] = {}
    return [as_json(item) for item in other] == prior


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        doc, rates = fixture(name)
        with patch.object(measurement, "quote", wraps=measurement.quote) as count:
            result = evaluate(doc, rates)
            calls = count.call_count
        sample = []
        for _ in range(9):
            started = perf_counter_ns()
            evaluate(doc, rates)
            sample.append((perf_counter_ns() - started) / 1000)
        digest = hashlib.sha256(as_json(result).encode()).hexdigest()
        rows[name] = dict(digest=digest, calls=calls, median_us=round(median(sample), 1),
                          error=result.get("error"), independent=independent(result))
    return rows


def compare(rows, baseline, contract):
    return all(row["digest"] == baseline[key]["digest"] and row["independent"] is True
               and row["error"] == baseline[key]["error"] and baseline[key]["calls"] - row["calls"] == contract["saved"][key]
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
