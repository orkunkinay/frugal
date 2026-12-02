"""Measure bounded reuse of exact GZIP results and identity decisions."""

from gzip import compress, decompress
from hashlib import sha256
from pathlib import Path
from time import perf_counter_ns
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_prefix_compression import fixtures

SUITE = "versioned-compression-verdict-reuse"
PROTOCOL = "rsi/compression-verdicts-protocol-v1.json"
HARNESS = "benchmarks/rsi_compression_verdicts.py"
INPUTS = ("benchmarks/rsi_prefix_compression.py",)


def event(key, payload="structured-text", gzip_allowed=True):
    return key, payload, gzip_allowed


def scenarios():
    return {
        "warm": [event(0)] * 20,
        "identity-verdict": [event(0, "uncompressible")] * 12,
        "identity-only": [event(0, gzip_allowed=False)] * 8,
        "missing-version": [event(None)] * 6,
        "encoded-oversize": [event(0)] * 6,
        "entry-churn": [event(key) for key in (0, 1, 2) * 3],
        "byte-churn": [event(key) for key in (0, 1) * 4],
        "two-versions": [event(0), event(0, gzip_allowed=False), event(0), event(1, "repetitive-middle"),
                         event(1, "repetitive-middle", gzip_allowed=False), event(1, "repetitive-middle")],
        "mixed-verdicts": [event(0, "uncompressible"), event(1), event(0, "uncompressible"),
                           event(2, "repetitive-middle"), event(0, "uncompressible")],
        "zero-byte-budget": [event(0, "uncompressible"), event(0, "uncompressible"), event(1), event(1)],
    }


def observe(rows, inputs, contract, memo_type=None, budget=None):
    view = sha256()
    compression_calls = compressor_bytes = encoded_bytes = encoded_count = exact = permitted = 0
    peak_bytes = peak_entries = 0

    def encode(body):
        nonlocal compression_calls, compressor_bytes
        compression_calls += 1
        compressor_bytes += len(body)
        encoded = compress(body, compresslevel=contract["gzip_level"], mtime=0)
        return encoded if len(encoded) < len(body) else None

    memo = memo_type(*budget, encode) if memo_type else None
    start = perf_counter_ns()
    for key, payload, accepted in rows:
        body = inputs[payload][0]
        result = memo.choose(key, body, accepted) if memo else (encode(body) if accepted else None)
        if result is not None:
            encoded_count += 1
            permitted += accepted
            exact += decompress(result) == body
        else:
            result = body
            permitted += 1
            exact += 1
        encoded_bytes += len(result)
        view.update(sha256(result).digest())
        if memo:
            peak_entries = max(peak_entries, len(memo.entries))
            peak_bytes = max(peak_bytes, sum(len(value) for value in memo.entries.values() if value is not None))
    elapsed_ns = perf_counter_ns() - start
    return dict(requests=len(rows), exact=exact, permitted=permitted, compression_calls=compression_calls,
                compressor_input_bytes=compressor_bytes, transferred_bytes=encoded_bytes,
                encoded_count=encoded_count, fingerprint=view.hexdigest(), elapsed_ns=elapsed_ns,
                retention=dict(entries=peak_entries, bytes=peak_bytes, **memo.statistics) if memo else None)


def measure(contract):
    try:
        from benchmarks.fixtures.compression_verdicts import RetainedEncoding
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.compression_verdicts":
            raise
        RetainedEncoding = None
    inputs = fixtures()
    return {name: dict(fresh=observe(rows, inputs, contract),
                       memo=observe(rows, inputs, contract, RetainedEncoding, contract["budgets"][name])
                       if RetainedEncoding else None) for name, rows in scenarios().items()}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        fresh, memo = row["fresh"], row["memo"]
        old = baseline[name]["fresh"]
        retained = memo["retention"]
        entries, stored_bytes = contract["budgets"][name]
        if not (baseline[name]["memo"] is None
                and all(value == old[field] for field, value in fresh.items() if field != "elapsed_ns")
                and all(memo[field] == fresh[field] for field in contract["parity"])
                and memo["requests"] == memo["exact"] == memo["permitted"]
                and memo["compressor_input_bytes"] <= fresh["compressor_input_bytes"]
                and memo["elapsed_ns"] > 0 and fresh["elapsed_ns"] > 0
                and [fresh["compression_calls"], memo["compression_calls"]] == contract["calls"][name]
                and [retained[field] for field in contract["counters"]] == contract["expected"][name]
                and retained["entries"] <= entries and retained["bytes"] <= stored_bytes):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
