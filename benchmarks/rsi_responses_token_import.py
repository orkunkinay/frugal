"""Check inclusive response token meters, cache lifetime writes and reasoning counts."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_messages_token_import import ALIAS, PRIVATE, cli
from engine.data import as_json, decode_json

SUITE = "direct-responses-cache-meter-import"
PROTOCOL = "rsi/responses-token-import-protocol-v1.json"
HARNESS = "benchmarks/rsi_responses_token_import.py"
INPUTS = ("benchmarks/rsi_messages_token_import.py",)
LIFETIMES = ("ttl_30m", "ttl_12h")


def record(input_count, cached, writes, output, reasoning, *, breakdown=None, total=None):
    inputs = {name: value for name, value in (("cached_tokens", cached), ("cache_write_tokens", writes))
              if value is not None}
    if breakdown is not None:
        inputs["cache_write_tokens_details"] = {f"{name}_tokens": value for name, value in zip(LIFETIMES, breakdown, strict=True)
                                                if value is not None}
    return dict(input_tokens=input_count, input_tokens_details=inputs, output_tokens=output,
                output_tokens_details={"reasoning_tokens": reasoning}, total_tokens=total)


FIXTURES = {
    "complete": record(7000, 2000, 3000, 400, 80, breakdown=(1000, 2000), total=7400),
    "legacy-no-write": record(5000, 1500, None, 900, 200, total=5900),
    "explicit-zero": record(30, 0, 0, 0, 0, total=30),
    "aggregate-only": record(100, 20, 10, 8, None, total=108),
    "one-lifetime": record(70, 10, 15, 3, None, breakdown=(None, 6), total=73),
    "derived-aggregate": record(70, 5, None, 4, 1, breakdown=(7, 9)),
    "missing-read": record(70, None, 10, 5, 2),
    "missing-output": record(70, 1, 0, None, None, total=71),
    "null-breakdowns": dict(input_tokens=70, input_tokens_details=None, output_tokens=4, output_tokens_details=None),
    "too-much-cache": record(100, 90, 11, 5, 0),
    "too-much-reasoning": record(100, 0, 0, 4, 5),
    "wrong-total": record(100, 0, 0, 4, 0, total=103),
    "fractional-total": record(100, 0, 0, 4, 0, total="104.2"),
    "unknown-lifetime": dict(record(100, 0, 10, 4, 0), input_tokens_details={"cache_write_tokens_details": {"ttl_6h_tokens": 10}}),
    "unreviewed-body": dict(record(100, 0, 0, 4, 0), prompt=PRIVATE),
    "unreviewed-output": dict(record(100, 0, 0, 4, 0), output_tokens_details={"reasoning_tokens": 0, "text": PRIVATE}),
}


def manually_normalized(usage):
    details = usage.get("input_tokens_details") or {}
    write = details.get("cache_write_tokens_details", {})
    return dict(ALIAS, input_accounting="total", input_tokens=usage.get("input_tokens"),
                output_tokens=usage.get("output_tokens"), cache_read_tokens=details.get("cached_tokens"),
                cache_write_tokens=details.get("cache_write_tokens"),
                reasoning_tokens=(usage.get("output_tokens_details") or {}).get("reasoning_tokens"),
                cache_write_buckets={name: write.get(f"{name}_tokens") for name in LIFETIMES})


def evaluate(name, path, available, contract):
    usage = FIXTURES[name]
    baseline = b""
    if name not in contract["invalid"]:
        path.write_text(as_json(manually_normalized(usage)))
        status, baseline, _ = cli(path)
        if status:
            raise ValueError("the reviewed manual fixture did not normalize")
    row = dict(available=available, manual=sha256(baseline).hexdigest() if baseline else None)
    if not available:
        return row
    path.write_text(as_json(dict(ALIAS, usage=usage)))
    status, output, errors = cli(path, "--format", "openai-responses")
    row.update(code=status, private=PRIVATE.encode() not in output + errors, equals=output == baseline if baseline else None)
    if status == 0:
        evidence = decode_json(output)
        values, diag = evidence["usage"], evidence["diagnostics"]
        ordered = ("uncached_input_tokens", "cache_read_tokens", "cache_write_ttl_30m_tokens",
                   "cache_write_ttl_12h_tokens", "output_tokens")
        row["values"] = [values[f"model/{name}"]["value"] for name in ordered]
        row["diag"] = [diag["total_input_tokens"], diag["cache_write_tokens"], diag["reasoning_tokens"],
                       diag["derived_cache_write_buckets"], diag["derived_cache_write_total"]]
    return row


def measure(contract):
    _, help_text, _ = cli("--help")
    with TemporaryDirectory() as directory:
        path = Path(directory) / "fixture.json"
        return {name: evaluate(name, path, b"openai-responses" in help_text, contract) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(row["available"] is True and baseline[key]["available"] is False and row["manual"] == baseline[key]["manual"]
               and row["private"] is True and row["code"] == (2 if key in contract["invalid"] else 0)
               and (key in contract["invalid"] or (row["equals"] is True and [row["values"], row["diag"]] == contract["expected"][key]))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
