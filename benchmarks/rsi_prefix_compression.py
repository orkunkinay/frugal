"""Test whether the first bytes reliably predict whole-body compression gains."""

from gzip import compress, decompress
from json import dumps
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run

SUITE = "prefix-only-compression-transfer"
PROTOCOL = "rsi/prefix-compression-protocol-v1.json"
HARNESS = "benchmarks/rsi_prefix_compression.py"


def fixtures():
    rng = Random(4322)
    text = dumps([dict(title=f"city event {index}", kind="music", venue="community theatre", evening=True)
                  for index in range(1600)], separators=(",", ":")).encode()
    plain = b'{"title":"Quarterly programme","active":true}'
    return {
        "structured-text": (text, True),
        "uncompressible": (rng.randbytes(262144), True),
        "encoded-text": (compress(text, compresslevel=9, mtime=0), True),
        "short-text": (plain, True),
        "identity-only": (text, False),
        "repetitive-tail": (rng.randbytes(1024) + b"New programme. " * 5000, True),
        "repetitive-middle": (rng.randbytes(1024) + b"New programme. " * 3500 + rng.randbytes(4096), True),
        "repetitive-prefix": (b"New programme. " * 160 + rng.randbytes(131072), True),
    }


def full_body(body, gzip_allowed, gzip, contract):
    if not gzip_allowed:
        return body, False
    encoded = gzip(body)
    return (encoded, True) if len(encoded) < len(body) else (body, False)


def observe(body, allowed, strategy, contract):
    times, records = [], []
    output = None
    for _ in range(contract["repetitions"]):
        inputs = []

        def gzip(data):
            inputs.append(len(data))
            return compress(data, compresslevel=contract["gzip_level"], mtime=0)

        start = perf_counter_ns()
        encoded, marked = strategy(body, allowed, gzip, contract)
        times.append(perf_counter_ns() - start)
        records.append((len(encoded), marked, tuple(inputs)))
        output = encoded, marked
    first = records[0]
    encoded, marked = output
    return dict(bytes=first[0], gzip=first[1], compression_calls=len(first[2]),
                compressor_input_bytes=sum(first[2]), stable=all(row == first for row in records),
                exact=(decompress(encoded) if marked else encoded) == body,
                allowed=gzip_allowed(marked, allowed), median_ns=int(median(times)), samples=len(times))


def gzip_allowed(marked, allowed):
    return not marked or allowed


def measure(contract):
    try:
        from benchmarks.fixtures.prefix_compression import choose_prefix
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.prefix_compression":
            raise
        choose_prefix = None
    inputs = fixtures()
    rows = {}
    for name in contract["scenarios"]:
        body, accepts = inputs[name]
        rows[name] = dict(raw_bytes=len(body), full=observe(body, accepts, full_body, contract),
                          prefix=observe(body, accepts, choose_prefix, contract) if choose_prefix else None)
    return rows


def compare(rows, baseline, contract):
    truth = ("stable", "exact", "allowed")
    for name, row in rows.items():
        current, previous = row["full"], baseline[name]["full"]
        if not (baseline[name]["prefix"] is None and row["raw_bytes"] == baseline[name]["raw_bytes"]
                and all(value == previous[field] for field, value in current.items() if field != "median_ns")):
            raise ValueError("compression workloads differ from the pinned baseline")
        if not all(all(result[field] is True for field in truth) and result["bytes"] <= row["raw_bytes"]
                   and result["samples"] == contract["repetitions"] and result["median_ns"] > 0
                   for result in (row["full"], row["prefix"])):
            raise ValueError("compression results failed the matched output controls")
    calibration = [rows[name] for name in contract["calibration"]]
    before = sum(row["raw_bytes"] - row["full"]["bytes"] for row in calibration)
    after = sum(row["raw_bytes"] - row["prefix"]["bytes"] for row in calibration)
    work = lambda key: sum(row[key]["compressor_input_bytes"] for row in calibration)
    return (100 * after >= contract["training_retention_percent"] * before
            and 100 * work("prefix") <= contract["training_input_percent"] * work("full")
            and all(100 * (rows[name]["raw_bytes"] - rows[name]["prefix"]["bytes"])
                    >= contract["holdout_retention_percent"] * (rows[name]["raw_bytes"] - rows[name]["full"]["bytes"])
                    for name in contract["holdout"]))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
