"""Verify direct offline Messages usage against reviewed manual normalization."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json, decode_json

SUITE = "direct-messages-cache-meter-import"
PROTOCOL = "rsi/messages-token-import-protocol-v1.json"
HARNESS = "benchmarks/rsi_messages_token_import.py"
PRIVATE = "PRIVATE_MESSAGE_BODY"
RANGES = ("ephemeral_5m", "ephemeral_1h")
WINDOW = {"start": "2026-10-01T00:00:00Z", "end": "2026-10-02T00:00:00Z"}
ALIAS = dict(version=1, scope="model-fixture", source="reviewed-message", account="model", workload="text-replay", window=WINDOW)


def raw(input_count=None, cached=None, writes=None, output=None, buckets=None):
    body = dict(input_tokens=input_count, cache_read_input_tokens=cached, cache_creation_input_tokens=writes,
                output_tokens=output)
    if buckets is not None:
        body["cache_creation"] = {f"{name}_input_tokens": value for name, value in zip(RANGES, buckets, strict=True)
                                  if value is not None}
    return body


FIXTURES = {
    "provider-example": raw(2048, 1800, 248, 503, (148, 100)),
    "zero-without-details": raw(10, 0, 0, 0),
    "missing-details": raw(30, 0, 10, 4),
    "missing-lifetime": raw(30, 10, 15, 4, (None, 6)),
    "derived-total": raw(30, 1, None, 4, (9, 6)),
    "null-details": dict(raw(20, 5, 9, 2), cache_creation=None),
    "only-input": {"input_tokens": 4},
    "only-output": {"output_tokens": 7},
    "inconsistent-write": raw(10, 0, 10, 4, (7, 6)),
    "fractional": raw("1.5", 0, 0, 2),
    "unsupported-lifetime": dict(raw(10, 0, 6, 3), cache_creation={"ephemeral_24h_input_tokens": 6}),
    "invalid-breakdown": dict(raw(10, 0, 6, 3), cache_creation=[]),
    "empty": {},
    "unreviewed-body": dict(raw(10, 0, 0, 2), content=PRIVATE),
    "unreviewed-envelope": raw(10, 0, 0, 2),
}


def cli(*args):
    result = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), "import-token-usage", *map(str, args)],
                            capture_output=True, timeout=10)
    return result.returncode, result.stdout, result.stderr


def manual(body):
    parts = body.get("cache_creation") or {}
    return dict(ALIAS, input_accounting="uncached", input_tokens=body.get("input_tokens"),
                cache_write_tokens=body.get("cache_creation_input_tokens"),
                cache_read_tokens=body.get("cache_read_input_tokens"), output_tokens=body.get("output_tokens"),
                cache_write_buckets={name: parts.get(f"{name}_input_tokens") for name in RANGES})


def evaluate(name, directory, available, contract):
    path = directory / "reviewed.json"
    message = FIXTURES[name]
    expected_status, baseline, _ = None, b"", None
    if name not in contract["invalid"]:
        path.write_text(as_json(manual(message)))
        expected_status, baseline, _ = cli(path)
        if expected_status:
            raise ValueError("manual usage normalization failed")
    row = dict(available=available, manual=sha256(baseline).hexdigest() if baseline else None)
    if not available:
        return row
    doc = dict(ALIAS, usage=message)
    if name == "unreviewed-envelope":
        doc["message"] = PRIVATE
    path.write_text(as_json(doc))
    status, output, errors = cli(path, "--format", "anthropic-messages")
    row.update(code=status, private=PRIVATE.encode() not in output + errors, match=output == baseline if baseline else None)
    if status == 0:
        evidence = decode_json(output)
        values = evidence["usage"]
        diagnostics = evidence["diagnostics"]
        names = ("uncached_input_tokens", "cache_read_tokens", "cache_write_ephemeral_5m_tokens",
                 "cache_write_ephemeral_1h_tokens", "output_tokens")
        row["counters"] = [values[f"model/{name}"]["value"] for name in names]
        row["diagnostics"] = [diagnostics["total_input_tokens"], diagnostics["cache_write_tokens"],
                              diagnostics["derived_cache_write_buckets"], diagnostics["derived_cache_write_total"]]
        row["scoped"] = (evidence["scope"] == ALIAS["scope"] and evidence["workload"] == ALIAS["workload"]
                         and evidence["window"] == WINDOW and evidence["coverage"] == "partial"
                         and evidence["source"] == ALIAS["source"] and all(item["unit"] == "tokens" for item in values.values())
                         and "cost" not in evidence and "pricing" not in evidence)
    return row


def measure(contract):
    _, help_text, _ = cli("--help")
    available = b"anthropic-messages" in help_text
    with TemporaryDirectory() as directory:
        return {name: evaluate(name, Path(directory), available, contract) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(row["available"] is True and baseline[key]["available"] is False and row["manual"] == baseline[key]["manual"]
               and row["private"] is True and row["code"] == (2 if key in contract["invalid"] else 0)
               and (key in contract["invalid"] or (row["match"] is True and row["scoped"] is True
                    and row["counters"] == contract["targets"][key][0] and row["diagnostics"] == contract["targets"][key][1]))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
