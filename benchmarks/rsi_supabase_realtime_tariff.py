"""Check dated Supabase Realtime message and peak connection billing blocks."""

from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import quote
from engine.data import as_json

SUITE = "supabase-realtime-packages"
PROTOCOL = "rsi/supabase-realtime-tariff-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_realtime_tariff.py"
AS_OF = "2026-12-03"
PAID = "supabase-realtime-pro-overages"
FREE = "supabase-realtime-free-allowances"
KEYS = ("realtime_messages", "realtime_peak_connections")
DATABASE = "pricing/catalog.json"


def prices(profiles, plan, messages, peak, on):
    if plan not in profiles:
        return None
    usage = {f"org/{key}": dict(unit="count", value=value) for key, value in zip(KEYS, (messages, peak))}
    result = quote(profiles, {"org": plan}, usage, "USD", on)
    details = result["accounts"]["org"]["meters"]
    return dict(total=str(result["modeled_total"]) if result["modeled_total"] is not None else None,
                components=[str(details[key]["cost"]) if details[key]["cost"] is not None else None for key in KEYS],
                stale=bool(result["stale"]))


def half_dollars(amount):
    if amount is None:
        return None
    halves = Fraction(amount) * 2
    if halves.denominator != 1:
        raise ValueError("unexpected fractional package charge")
    return int(halves)


def normalized(actual):
    if actual is None:
        return None
    # Tested tariffs have exact half-dollar increments.
    return [half_dollars(actual["total"]), list(map(half_dollars, actual["components"])), actual["stale"]]


def generated(profiles, trials):
    rng = Random(1969)
    oracle, matched = [], 0
    for _ in range(trials):
        messages, peak = rng.randrange(13_000_000), rng.randrange(0, 10_000)
        packages = (max(0, messages - 5_000_000) + 999_999) // 1_000_000
        slots = (max(0, peak - 500) + 999) // 1000
        expected = [packages * 5 + slots * 20, [packages * 5, slots * 20], False]
        oracle.append(expected)
        matched += normalized(prices(profiles, PAID, messages, peak, AS_OF)) == expected
    return dict(cases=trials, matched=matched, oracle=sha256(as_json(oracle).encode()).hexdigest())


def measure(contract):
    profiles = json.loads((ROOT / DATABASE).read_text())["profiles"]
    reports = {}
    for case in contract["scenarios"]:
        if case == "seeded":
            reports[case] = generated(profiles, contract["trials"])
        elif case == "egress-profile":
            reports[case] = sha256(as_json({name: profiles[name] for name in ("supabase-free", "supabase-pro")}).encode()).hexdigest()
        else:
            plan, messages, peak, date = contract["inputs"][case]
            reports[case] = normalized(prices(profiles, plan, messages, peak, date))
    return reports


def compare(rows, prior, contract):
    seeded, reference = rows["seeded"], prior["seeded"]
    return (rows["egress-profile"] == prior["egress-profile"]
            and seeded["cases"] == contract["trials"] == seeded["matched"]
            and reference["matched"] == 0 and reference["oracle"] == seeded["oracle"]
            and all(prior[key] is None and rows[key] == expected for key, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
