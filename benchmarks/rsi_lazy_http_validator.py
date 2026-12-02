"""Compare bounded first-read digest retention with two HTTP validation baselines."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.conditional_payload import ConditionalPayload
from benchmarks.frozen import run
from benchmarks.rsi_conditional_payload import FIXTURES, event, experiment

SUITE = "bounded-first-read-http-validator"
PROTOCOL = "rsi/lazy-http-validator-protocol-v1.json"
HARNESS = "benchmarks/rsi_lazy_http_validator.py"
INPUTS = ("benchmarks/fixtures/conditional_payload.py", "benchmarks/rsi_conditional_payload.py")
EXTRA = {
    "turnover": [event(key=key) for key in ("a", "b", "c") * 4],
    "partial-locality": [event(key=key) for key in ("a", "b", "a", "c", "a", "b", "a")],
}


def experiment_retaining(events, validator_type, capacity):
    holder = []

    def factory(arm, variants, render, fingerprint):
        validator = validator_type(capacity, render, fingerprint)
        holder.append(validator)
        return validator

    results = experiment(events, factory, "retained")
    results["metadata"] = holder[0].statistics
    return results


def measure(contract):
    try:
        from benchmarks.fixtures.lazy_http_validator import RetainedValidator
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.lazy_http_validator":
            raise
        RetainedValidator = None
    fixture = FIXTURES | EXTRA
    rows = {}
    for key in contract["scenarios"]:
        events = fixture[key]
        row = {arm: experiment(events, ConditionalPayload, arm) for arm in ("late", "early")}
        if RetainedValidator:
            row["retained"] = experiment_retaining(events, RetainedValidator, contract["capacities"].get(key, 8))
        rows[key] = row
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        late, early, retained = (row[arm] for arm in ("late", "early", "retained"))
        if baseline[key] != dict(late=late, early=early):
            return False
        if not (retained["expected_headers"]
                and all(retained[field] == late[field] == early[field] for field in contract["parity"])
                and retained["publication_renders"] == retained["publication_hashes"] == 0
                and [retained[field] for field in ("renders", "hashes")] == contract["counts"][key]
                and [retained["metadata"][field] for field in contract["metadata"]] == contract["targets"][key]
                and retained["metadata"]["peak"] <= contract["capacities"].get(key, 8)):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
