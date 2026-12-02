"""Test cost comparisons with equal counts but different replay inputs."""

from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.measurement import measurement
from engine.policy import check

SUITE = "measured-workload-fingerprint-gate"
PROTOCOL = "rsi/workload-digest-protocol-v1.json"
HARNESS = "benchmarks/rsi_workload_digest.py"
ABSENT = object()


def digest(requests):
    return sha256(as_json(requests).encode()).hexdigest()


FIRST_REQUESTS = [["browse", "single"], ["filter", "weekly"], ["browse", "next"]]
FINGERPRINT = digest(FIRST_REQUESTS)
REORDERED = digest(list(reversed(FIRST_REQUESTS)))
REPLACED = digest([FIRST_REQUESTS[0], ["filter", "monthly"], FIRST_REQUESTS[2]])


def raw_sample(transfer, fingerprint=FINGERPRINT):
    sample = dict(version=1, scope="storefront", source="synthetic workload", workload="repeatable",
                  usage={key: dict(unit="count", value=value) for key, value in (
                      ("requests", 3), ("browse", 2), ("filter", 1), ("transfer", transfer))})
    if fingerprint is not ABSENT:
        sample["workload_sha256"] = fingerprint
    return sample


def evaluate(name):
    before, after = raw_sample(100), raw_sample(20)
    policy = dict(version=1, scope="storefront", match={"requests": "count"},
                  match_partition=dict(total="requests", unit="count", classes=["browse", "filter"]),
                  match_workload_digest=True, constraints=[
                      dict(id="cap", metric="transfer", unit="count", op="max", limit=150),
                      dict(id="growth", metric="transfer", unit="count", op="max_increase", limit=0)])
    if name in {"ordinary", "disabled"}:
        before, after = raw_sample(100, ABSENT), raw_sample(20, ABSENT)
        if name == "ordinary":
            del policy["match_workload_digest"]
        else:
            policy["match_workload_digest"] = False
    if name in {"reordered", "different-unapproved"}:
        after = raw_sample(120 if name == "different-unapproved" else 20, REORDERED)
    if name == "changed-parameter":
        after = raw_sample(20, REPLACED)
    if name == "missing":
        after = raw_sample(20, ABSENT)
    if name == "null-unapproved":
        after = raw_sample(120, None)
    if name in {"increase", "approved-increase"}:
        after = raw_sample(120)
    if name in {"approved-increase", "different-unapproved", "null-unapproved"}:
        policy["exceptions"] = {"growth": dict(bound=25, approval="review", reason="approved increase",
                                               expires="2026-12-02")}
    if name == "changed-partition":
        after["usage"]["browse"]["value"], after["usage"]["filter"]["value"] = 1, 2
        after["workload_sha256"] = REPLACED
    if name == "cap-breach":
        after = raw_sample(160, REPLACED)
    if name == "no-regression":
        policy["constraints"].pop()
    if name == "option-type":
        policy["match_workload_digest"] = 1
    if name == "no-workload":
        before["workload"] = after["workload"] = None
    if name == "uppercase":
        after["workload_sha256"] = FINGERPRINT.upper()
    if name == "numeric":
        after["workload_sha256"] = 256
    after = measurement(after)
    before = None if name == "no-baseline" else measurement(before)
    if name == "projected":
        before["kind"] = after["kind"] = "projected"
    if name == "raw-malformed":
        after["workload_sha256"] = "f" * 65
    outcome = check(policy, after, before, as_of="2026-12-02")
    serialized = as_json(outcome)
    return dict(error=None, statuses=[item["status"] for item in outcome["checks"]],
                pass_=outcome["pass_"], match=outcome.get("workload_digest_match"),
                digest_kept="workload_sha256" in after,
                report_private=all(value not in serialized for value in (FINGERPRINT, REORDERED, REPLACED)),
                report_sha256=sha256(serialized.encode()).hexdigest())


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        try:
            rows[name] = evaluate(name)
        except ValueError as error:
            rows[name] = dict(error=str(error))
    return rows


def compare(rows, baseline, contract):
    return (all(rows[name] == {"error": error} for name, error in contract["errors"].items())
            and all([row["statuses"], row["pass_"], row["match"], row["digest_kept"]] == expected
                    and row["report_private"] is True
                    for name, expected in contract["expected"].items() for row in [rows[name]])
            and all(rows[name] == baseline[name] for name in ("ordinary", "disabled"))
            and all(baseline[name]["pass_"] is True and baseline[name]["match"] is None
                    for name in contract["false_savings_controls"]))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
