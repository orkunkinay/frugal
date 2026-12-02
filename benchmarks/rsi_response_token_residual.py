"""Check exact recovery from an inclusive combined token total."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.token_usage import normalize_openai_responses

SUITE = "combined-response-token-residual"
PROTOCOL = "rsi/response-token-residual-protocol-v1.json"
HARNESS = "benchmarks/rsi_response_token_residual.py"


def document(aggregate, inputs, outputs, reasoning, cached=20, writes=10):
    return dict(version=1, scope="response-fixture", source="reviewed-response", account="inference",
                usage=dict(total_tokens=aggregate, input_tokens=inputs, output_tokens=outputs,
                           input_tokens_details=dict(cached_tokens=cached, cache_write_tokens=writes),
                           output_tokens_details=dict(reasoning_tokens=reasoning)))


FIXTURES = {
    "recover-output": document(100, 70, None, 10),
    "recover-input": document(100, None, 30, 10),
    "recover-hidden-writes": document(100, None, 30, 10, writes=None),
    "reasoning-exceeds-output": document(100, 70, None, 31),
    "reasoning-exceeds-both": document(30, None, None, 31, cached=None, writes=None),
    "inconsistent-derived-input": document(100, None, 90, None),
    "none-missing": document(100, 70, 30, 10),
    "both-missing": document(100, None, None, 10),
    "no-combined": document(None, 70, None, 10),
    "recover-zero": document(100, 100, None, 0),
}


def observed(raw):
    saved = as_json(raw)
    default = normalize_openai_responses(raw)
    old_digest = sha256(as_json(default).encode()).hexdigest()
    try:
        report = normalize_openai_responses(raw, include_bounds=True)
    except ValueError as error:
        return dict(ordinary=old_digest, unchanged=as_json(raw) == saved, error=str(error), counts=None,
                    derived=None, bounded=None, partial=None)
    prefix = "inference/"
    counts = [report["diagnostics"]["total_input_tokens"],
              report["usage"][prefix + "output_tokens"]["value"],
              report["usage"][prefix + "uncached_input_tokens"]["value"]]
    bounded = (report.get("usage_bounds", {}).get(prefix + "uncached_input_tokens") or {}).get("high")
    return dict(ordinary=old_digest, unchanged=as_json(raw) == saved, error=None, counts=counts,
                derived=report["diagnostics"].get("derived_response_token_subtotal"),
                bounded=bounded, partial=report["coverage"] == "partial" and "cost" not in report)


def measure(contract):
    rows = {name: observed(FIXTURES[name]) for name in contract["scenarios"] if name != "seeded"}
    rng = Random(8423)
    matches = 0
    for _ in range(contract["trials"]):
        cached, writes, ordinary, output = (rng.randrange(41) for _ in range(4))
        total_input = ordinary + cached + writes
        hidden_input = rng.randrange(2) == 0
        raw = document(total_input + output, None if hidden_input else total_input,
                       output if hidden_input else None, rng.randrange(output + 1), cached, writes)
        result = observed(raw)
        matches += (result["counts"] == [total_input, output, ordinary]
                    and result["derived"] == ("input_tokens" if hidden_input else "output_tokens"))
    rows["seeded"] = dict(trials=contract["trials"], matches=matches)
    return rows


def compare(rows, baseline, contract):
    return (baseline["seeded"]["matches"] == 0
            and rows["seeded"]["trials"] == rows["seeded"]["matches"] == contract["trials"]
            and all(item["ordinary"] == baseline[key]["ordinary"] and item["unchanged"] is True
                    and item["error"] == contract["errors"].get(key)
                    and (key in contract["errors"] or (item["partial"] is True
                         and [item["counts"], item["derived"], item["bounded"]] == contract["expected"][key]))
                    for key, item in rows.items() if key != "seeded"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
