"""Check per-meter bounds against all feasible disjoint token assignments."""

from copy import deepcopy
from hashlib import sha256
from inspect import signature
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.measurement import measurement
from engine.policy import check
from engine.token_usage import normalize_token_usage

SUITE = "partial-token-quota-bounds"
PROTOCOL = "rsi/partial-token-bounds-protocol-v1.json"
HARNESS = "benchmarks/rsi_partial_token_bounds.py"
BUCKETS = ("short", "long")


def document(total, read, writes, *, write_buckets=None, mode="total"):
    result = dict(version=1, scope="token-fixture", source="reviewed-counts", account="inference",
                  input_accounting=mode, input_tokens=total, cache_read_tokens=read,
                  cache_write_tokens=writes, output_tokens=4)
    if write_buckets is not None:
        result["cache_write_buckets"] = dict(zip(BUCKETS, write_buckets, strict=True))
    return result


FIXTURES = {
    "shared-remainder": document(100, 40, None),
    "exhausted-read": document(100, 100, None),
    "empty-input": document(0, None, None, write_buckets=(None, None)),
    "exhausted-lower-writes": document(10, 3, None, write_buckets=(7, None)),
    "known-write-split": document(10, None, 10, write_buckets=(None, None)),
    "write-split-only": document(3, None, 10, write_buckets=(None, None), mode="uncached"),
    "state-unknown": document(None, 0, None, write_buckets=(None, None)),
    "all-complete": document(10, 2, 4, write_buckets=(2, 2)),
    "lower-exceeds-total": document(10, 3, None, write_buckets=(8, None)),
}


def meters(report):
    names = (["uncached_input_tokens", "cache_read_tokens"]
             + (["cache_write_short_tokens", "cache_write_long_tokens"]
                if "inference/cache_write_short_tokens" in report["usage"] else ["cache_write_tokens"]))
    return [[report["usage"][f"inference/{name}"]["value"],
             (report.get("usage_bounds", {}).get(f"inference/{name}") or {}).get("high")] for name in names]


def quota_checks(report):
    check_inputs = measurement(report)
    policy = dict(version=1, scope=report["scope"], constraints=[dict(
        id="ordinary-input", metric="inference/uncached_input_tokens", unit="tokens", op="max", limit=60, allow_bounded=True)])
    outcomes = []
    for limit in [60, 59]:
        policy["constraints"][0]["limit"] = limit
        result = check(policy, check_inputs)
        outcomes.append([result["pass_"], result["checks"][0]["status"]])
    return outcomes


def observe(name, available):
    raw = FIXTURES[name]
    saved = deepcopy(raw)
    try:
        ordinary = normalize_token_usage(raw)
        improved = normalize_token_usage(raw, include_bounds=True) if available else None
    except ValueError as error:
        return dict(available=available, unchanged=raw == saved, error=str(error))
    return dict(available=available, unchanged=raw == saved, error=None, ordinary=sha256(as_json(ordinary).encode()).hexdigest(),
                meters=meters(improved) if improved else None,
                derived=improved["diagnostics"].get("zero_from_input_totals", []) if improved else None,
                write_total=improved["diagnostics"]["cache_write_tokens"] if improved else None,
                decisions=quota_checks(improved) if improved and name == "shared-remainder" else None)


def oracle(total, read, writes, buckets):
    possible = [[], [], [], []]
    for ordinary in range(total + 1):
        for cached in range(total - ordinary + 1):
            if read is not None and cached != read:
                continue
            remaining = total - ordinary - cached
            if writes is not None and remaining != writes:
                continue
            for short in range(remaining + 1):
                long = remaining - short
                if (buckets[0] is None or short == buckets[0]) and (buckets[1] is None or long == buckets[1]):
                    for readings, value in zip(possible, (ordinary, cached, short, long), strict=True):
                        readings.append(value)
    return [[values[0], None] if min(values) == max(values) else [None, max(values)] for values in possible]


def measure(contract):
    available = "include_bounds" in signature(normalize_token_usage).parameters
    rows = {name: observe(name, available) for name in contract["scenarios"] if name != "seeded"}
    random = Random(216)
    correct = ran = 0
    for _ in range(contract["trials"]):
        ordinary, read, short, long = (random.randrange(4) for _ in range(4))
        total = ordinary + read + short + long
        observed = [(value if random.randrange(2) else None) for value in (read, short + long, short, long)]
        cached, writes, *buckets = observed
        expected = oracle(total, cached, writes, buckets)
        if available:
            actual = normalize_token_usage(document(total, cached, writes, write_buckets=buckets), include_bounds=True)
            correct += meters(actual) == expected
            ran += 1
    rows["seeded"] = dict(trials=contract["trials"], ran=ran, correct=correct)
    return rows


def compare(rows, baseline, contract):
    seeded = rows["seeded"]
    return (baseline["seeded"]["ran"] == 0 and seeded["trials"] == seeded["ran"] == seeded["correct"] == contract["trials"]
            and all(row["available"] is True and baseline[key]["available"] is False and row["unchanged"] is True
                    and row["error"] == baseline[key]["error"] == contract["errors"].get(key)
                    and (key in contract["errors"] or (row["ordinary"] == baseline[key]["ordinary"]
                         and row["meters"] == contract["targets"][key]
                         and row["derived"] == contract["zeros"].get(key, [])
                         and row["write_total"] == contract["writes"].get(key)
                         and row["decisions"] == contract["decisions"].get(key)))
                    for key, row in rows.items() if key != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
