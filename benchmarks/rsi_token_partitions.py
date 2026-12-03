"""Check token accounting preserves usable totals for offline cost quotes."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, decode_json
from engine.token_usage import normalize_anthropic_messages, normalize_openai_responses, normalize_token_usage
from engine.usage_quotes import quote_usage_bounds

SUITE = "token-usage-partition-handoff"
PROTOCOL = "rsi/token-partition-protocol-v1.json"
HARNESS = "benchmarks/rsi_token_partitions.py"
DATE = "2026-12-03"


def fixture(name):
    base = dict(version=1, scope="reviewed-token-meter", source="synthetic-replay", account="model")
    document = dict(base, input_accounting="total", input_tokens=100, cache_read_tokens=40,
                    cache_write_tokens=None, output_tokens=60)
    if name in {"split", "write-only", "known-buckets"}:
        document["cache_write_tokens"] = 30
        document["cache_write_buckets"] = {"short": None, "long": None}
        if name == "split":
            document["cache_read_tokens"] = None
        elif name == "known-buckets":
            document["cache_write_buckets"]["short"] = 8
    if name == "zero-remainder":
        document["cache_read_tokens"] = 100
    if name == "invalid":
        document["cache_read_tokens"] = 101
    if name in {"messages", "cli"}:
        usage = dict(input_tokens=11, output_tokens=6, cache_read_input_tokens=4, cache_creation_input_tokens=8)
        return normalize_anthropic_messages, "anthropic-messages", dict(base, usage=usage)
    if name in {"responses", "combined-only"}:
        usage = dict(total_tokens=160, input_tokens_details={"cached_tokens": 40},
                     output_tokens_details={"reasoning_tokens": 6})
        if name == "responses":
            usage["output_tokens"] = 60
        return normalize_openai_responses, "openai-responses", dict(base, usage=usage)
    return normalize_token_usage, "reviewed", document


def handoff(report):
    rate = lambda price: dict(unit="tokens", tiers=[dict(up_to=None, price=price)])
    names = dict(uncached_input_tokens=1, cache_read_tokens=2, cache_write_tokens=4, output_tokens=0)
    profile = dict(currency="USD", fixed=0, retrieved=DATE, valid_days=2, sources=["Synthetic prices"],
                   meters={meter: rate(price) for meter, price in names.items()})
    measurement = dict(report, accounts={"model": "synthetic"}, currency="USD", budget=130)
    result = quote_usage_bounds(measurement, {"synthetic": profile}, DATE)
    return [format(result["charges"]["low"], "f"), result["charges"]["high"], result["budget"]["status"]]


def evaluate(name):
    convert, style, params = fixture(name)
    try:
        baseline = convert(params, include_bounds=True)
    except ValueError:
        baseline = "invalid"
    try:
        candidate = convert(params, include_partitions=True)
    except TypeError as error:
        if "include_partitions" not in str(error):
            raise
        return dict(before=handoff(baseline), after=None) if name == "handoff" else None
    except ValueError:
        return "invalid"
    if name == "handoff":
        return dict(before=handoff(baseline), after=handoff(candidate))
    if name == "cli":
        with TemporaryDirectory(prefix="frugal-token-partition-") as folder:
            envelope = Path(folder) / "usage.json"
            envelope.write_text(as_json(params))
            args = [sys.executable, str(ROOT / "scripts/frugal.py"), "import-token-usage", str(envelope),
                    "--format", style]
            main = subprocess.run([*args, "--partitions"], capture_output=True, timeout=10, check=True)
            old = subprocess.run([*args, "--bounds"], capture_output=True, timeout=10, check=True)
        if decode_json(main.stdout) != candidate or decode_json(old.stdout) != baseline:
            return "cli-mismatch"
    partitions = candidate.pop("usage_partitions", [])
    return dict(groups=partitions, preserved=candidate == baseline, coverage=candidate["coverage"])


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (rows == contract["expected"] and all(old is None for name, old in baseline.items() if name != "handoff")
            and baseline["handoff"] == dict(before=rows["handoff"]["before"], after=None))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
