"""Reconcile reviewed inference counts and compare synthetic price components."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cost import quote

SUITE = "reconcile-ai-token-meters"
PROTOCOL = "rsi/token-reconciliation-protocol-v1.json"
HARNESS = "benchmarks/rsi_token_usage.py"

PRICES = {"uncached_input_tokens": 2, "cache_read_tokens": ".25", "cache_write_short_tokens": 3,
          "cache_write_long_tokens": 5, "output_tokens": 4, "cache_write_tokens": 3}


def fixture(name):
    document = dict(version=1, source="reviewed-export", scope="text-usage", account="chat",
                    workload="same-inference-work", input_accounting="total", input_tokens=12000,
                    cache_read_tokens=4000, cache_write_tokens=7000,
                    cache_write_buckets={"short": 3000, "long": 4000}, output_tokens=2000, reasoning_tokens=500,
                    window={"start": "2026-12-01T00:00:00Z", "end": "2026-12-02T00:00:00Z"})
    if name == "exclusive":
        document.update(input_accounting="uncached", input_tokens=1000)
    elif name == "single-write-rate":
        document.pop("cache_write_buckets")
    elif name == "one-missing-write":
        document["cache_write_buckets"]["long"] = None
    elif name == "missing-write-total":
        document["cache_write_tokens"] = None
    elif name == "missing-parts":
        document["cache_write_buckets"] = dict(short=None, long=None)
    elif name == "missing-read":
        document["cache_read_tokens"] = None
    elif name == "known-zero":
        for key in ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens", "reasoning_tokens"):
            document[key] = 0
        document["cache_write_buckets"] = dict(short=None, long=None)
    elif name == "missing-output":
        document["output_tokens"] = None
    elif name == "input-overflow":
        document.update(input_tokens=3000, cache_write_tokens=None, cache_write_buckets={"short": None, "long": None})
    elif name == "write-overflow":
        document["cache_write_tokens"] = 6000
    elif name == "output-overflow":
        document["reasoning_tokens"] = 2001
    elif name == "fractional":
        document["output_tokens"] = "2000.5"
    elif name == "unexpected-field":
        document["raw_prompt"] = "PRIVATE_FIXTURE"
    elif name == "wrong-accounting":
        document["input_accounting"] = "unverified"
    return document


def evaluate(document, normalize):
    try:
        result = normalize(document)
    except ValueError as error:
        return dict(error=str(error))
    assert result["kind"] == "measured" and result["coverage"] == "partial"
    assert result["window"] == document["window"] and result["workload"] == document["workload"]
    usage = result["usage"]
    assert all(item["unit"] == "tokens" for item in usage.values())
    assert "reasoning_tokens" not in " ".join(usage)
    if "cache_write_buckets" in document:
        assert "chat/cache_write_tokens" not in usage
    profile = dict(currency="USD", fixed=0, retrieved="2026-12-02", sources=["synthetic input"], meters={
        key.removeprefix("chat/"): dict(unit="tokens", tiers=[dict(up_to=None,
            price=PRICES[key.removeprefix("chat/")], per=1000)])
        for key in usage})
    bill = quote({"fixture": profile}, {"chat": "fixture"}, usage, "USD", "2026-12-02")
    total = bill["modeled_total"]
    diagnostic = result["diagnostics"]
    assert diagnostic["reasoning_tokens"] == document["reasoning_tokens"]
    return dict(observed=[usage["chat/uncached_input_tokens"]["value"], diagnostic["total_input_tokens"],
                          diagnostic["cache_write_tokens"], usage["chat/output_tokens"]["value"],
                          None if total is None else format(total.normalize(), "f"),
                          diagnostic["derived_cache_write_buckets"], diagnostic["derived_cache_write_total"]])


def measure(contract):
    try:
        from engine.token_usage import normalize_token_usage
    except ModuleNotFoundError as error:
        if error.name != "engine.token_usage":
            raise
        return {name: dict(adapter=False) for name in contract["scenarios"]}
    return {name: dict(adapter=True, **evaluate(fixture(name), normalize_token_usage)) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(row["adapter"] is True and
               (row["error"] == contract["errors"][key] if key in contract["errors"] else
                row["observed"] == contract["expected"][key])
               for key, row in rows.items()) and any(not row["adapter"] for row in baseline.values())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
