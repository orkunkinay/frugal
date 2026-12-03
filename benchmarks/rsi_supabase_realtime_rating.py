"""Test organization Realtime meters against independent project and delivery arithmetic."""

from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine.usage_quotes import quote_usage_bounds

SUITE = "supabase-realtime-usage-rating"
PROTOCOL = "rsi/supabase-realtime-rating-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_realtime_rating.py"
FIELDS = ("postgres_deliveries", "broadcast_sends", "broadcast_deliveries", "other_rated_messages")
METERS = ("org/realtime_messages", "org/realtime_peak_connections")
PRIVATE = "PROJECT_ALIAS_PRIVATE_FIXTURE"
AS_OF = "2026-12-03"


def timestamp(day):
    return (datetime(2026, 11, 1, tzinfo=timezone.utc) + timedelta(days=day)).isoformat().replace("+00:00", "Z")


def document(matrix, counts):
    projects = [PRIVATE, *(f"project-{index}" for index in range(1, len(matrix[0])))]
    buckets = [dict(through=timestamp(index), peaks=dict(zip(projects, row, strict=True)))
               for index, row in enumerate(matrix, 1)]
    return dict(version=1, kind="measured", scope="synthetic-realtime-account", source="reviewed-fixture", account="org",
                profile="supabase-realtime-pro-overages", budget=12,
                window=dict(start=timestamp(0), end=timestamp(len(matrix))),
                messages=dict(coverage="complete", counts=dict(zip(FIELDS, counts, strict=True))),
                connections=dict(coverage="complete", projects=projects, buckets=buckets))


def fixture(name):
    matrix, counts = [[450, 0], [0, 450]], [4000000, 600000, 500000, 0]
    if name == "published-peaks":
        matrix, counts = [[80, 120], [100, 110], [90, 150]], [1800000, 0, 0, 0]
    if name == "empty-observations":
        matrix = [[None, None]]
        counts = [None, None, None, None]
    if name == "zero":
        matrix, counts = [[0, 0], [0, 0]], [0, 0, 0, 0]
    doc = document(matrix, counts)
    if name == "missing-delivery":
        doc["messages"]["counts"]["other_rated_messages"] = None
    if name == "partial-messages":
        doc["messages"]["coverage"] = "partial"
    if name == "missing-peak":
        doc["connections"]["buckets"][0]["peaks"][PRIVATE] = None
    if name == "partial-peaks":
        doc["connections"]["coverage"] = "partial"
    if name == "truncated-cycle":
        doc["window"]["end"] = timestamp(3)
    if name == "unknown-project":
        doc["connections"]["buckets"][0]["peaks"]["unknown"] = 10
    if name == "wrong-cycle":
        doc["connections"]["buckets"][1]["through"] = timestamp(3)
    if name == "duplicate-date":
        doc["connections"]["buckets"][1]["through"] = timestamp(1)
    if name == "fractional":
        doc["messages"]["counts"]["broadcast_sends"] = "0.5"
    if name == "duplicate-project":
        doc["connections"]["projects"].append(PRIVATE)
    if name == "projected":
        doc["kind"] = "projected"
    return doc, max(0, *(sum(v or 0 for v in row) for row in matrix))


def evaluate(doc, profiles):
    try:
        from engine.supabase_realtime import rate_realtime
    except ModuleNotFoundError as error:
        if error.name != "engine.supabase_realtime":
            raise
        return None
    try:
        rated = rate_realtime(doc)
    except ValueError:
        return {"invalid": True}
    result = dict(coverage=rated["coverage"], kind=rated["kind"],
                  exact=[rated["usage"][key]["value"] for key in METERS],
                  bounds=[rated["usage_bounds"].get(key) for key in METERS],
                  private=PRIVATE in as_json(rated))
    if rated["kind"] == "measured":
        estimate = quote_usage_bounds(rated, profiles, AS_OF, require_budget=True)
        result["charges"] = [None if estimate["charges"][key] is None else format(estimate["charges"][key], "f")
                             for key in ("low", "high")]
        result["decision"] = estimate["budget"]["status"]
    return result


def generated(profiles, trials):
    exact, matched = [], 0
    rng = Random(59453)
    differences, false_free = 0, 0
    for _ in range(trials):
        row_count, scope_count = rng.randint(2, 7), rng.randint(2, 9)
        matrix = [[rng.randrange(800) for _ in range(scope_count)] for _ in range(row_count)]
        counts = [rng.randrange(3_000_000) for _ in FIELDS]
        actual = evaluate(document(matrix, counts), profiles)
        peaks = sum(max(bucket) for bucket in zip(*matrix, strict=True))
        messages = sum(counts)
        expected = [messages, peaks]
        peak_excess = max(0, peaks - 500)
        message_excess = max(0, messages - 5_000_000)
        half_dollars = ((peak_excess + 999) // 1000) * 20 + ((message_excess + 999999) // 1000000) * 5
        amount = str(half_dollars // 2) + (".5" if half_dollars % 2 else "")
        exact.append([expected, amount])
        matched += (actual is not None and actual["exact"] == expected and not actual["private"]
                    and all(None is bound for bound in actual["bounds"]) and actual["charges"] == [amount, amount])
        naive_peak = max(map(sum, matrix))
        differences += naive_peak < peaks
        false_free += naive_peak <= 500 < peaks
    return dict(cases=trials, matched=matched, lower_peak_cohorts=differences, false_free=false_free,
                oracle=sha256(as_json(exact).encode()).hexdigest())


def measure(contract):
    profiles = json.loads((ROOT / "pricing/catalog.json").read_text())["profiles"]
    rows = {}
    for name in contract["scenarios"]:
        if name == "seeded":
            rows[name] = generated(profiles, contract["trials"])
        else:
            doc, naive = fixture(name)
            rows[name] = dict(naive=naive, actual=evaluate(doc, profiles))
    return rows


def compare(rows, control, contract):
    seed, old = rows["seeded"], control["seeded"]
    return (seed["matched"] == seed["cases"] == contract["trials"] and old["matched"] == 0
            and dict(seed, matched=0) == old and seed["lower_peak_cohorts"] >= contract["minimum_peak_mismatches"]
            and all(control[name]["actual"] is None and row["naive"] == control[name]["naive"]
                    and row["actual"] == contract["expected"][name]
                    for name, row in rows.items() if name != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
