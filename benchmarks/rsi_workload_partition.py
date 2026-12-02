"""Test regressions with matched totals and changed or incomplete workload classes."""

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.measurement import measurement
from engine.policy import check

SUITE = "measured-workload-partition-gate"
PROTOCOL = "rsi/measured-partition-protocol-v1.json"
HARNESS = "benchmarks/rsi_workload_partition.py"


def sample(origin, total=100, light=70, heavy=30, *, unit="count"):
    usage = dict(requests=dict(unit="count", value=total), browse=dict(unit="count", value=light),
                 filtered=dict(unit=unit, value=heavy), transfer=dict(unit="MB", value=origin))
    return measurement(dict(version=1, scope="storefront", workload="fixed-traffic",
                            source="frozen synthetic input", coverage="partial", usage=usage))


def fixture(name):
    before, after = sample(100), sample(80)
    policy = dict(version=1, scope="storefront", constraints=[
        dict(id="cap", metric="transfer", unit="MB", op="max", limit=150),
        dict(id="growth", metric="transfer", unit="MB", op="max_increase", limit=5)])
    if name != "ordinary":
        policy["match_partition"] = dict(total="requests", unit="count", classes=["browse", "filtered"])
    else:
        policy["match"] = {"requests": "count"}
    if name in {"shifted", "unapproved-mix"}:
        after = sample(80 if name == "shifted" else 130, light=90, heavy=10)
    if name == "missing-class":
        del after["usage"]["filtered"]
    if name == "partial-sum":
        after = sample(80, light=60)
    if name == "overlap":
        after = sample(80, light=80)
    if name == "fractional":
        after = sample(80, light="70.5", heavy="29.5")
    if name == "different-total":
        after = sample(80, total=200, light=140, heavy=60)
    if name == "wrong-unit":
        after = sample(80, unit="sessions")
    if name == "missing-baseline":
        before = None
    if name in {"zero", "zero-per"}:
        before, after = sample(100, 0, 0, 0), sample(80, 0, 0, 0)
    if name == "zero-per":
        policy["constraints"][1]["per"] = dict(metric="requests", unit="count")
    if name == "window":
        policy["match_window"] = "duration"
    if name == "approved":
        after = sample(130)
    if name in {"approved", "unapproved-mix"}:
        policy["exceptions"] = {"growth": dict(bound=40, approval="review", reason="reviewed transfer increase",
                                               expires="2026-12-02")}
    if name == "duplicate-names":
        policy["match_partition"]["classes"] = ["browse", "browse"]
    if name == "projected":
        before["kind"] = after["kind"] = "projected"
    return policy, after, before


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        try:
            result = check(*fixture(name), as_of="2026-12-02")
        except ValueError as error:
            rows[name] = dict(error=str(error), cap=None, observed=None, digest=None)
            continue
        cap, growth = result["checks"]
        rows[name] = dict(error=None, cap=json.loads(as_json(cap)), observed=[growth["status"],
                                                         result.get("partition_match", {}).get("status"),
                                                         result["pass_"]],
                          digest=hashlib.sha256(as_json(result).encode()).hexdigest())
    return rows


def compare(rows, baseline, contract):
    return all(row["error"] == contract["errors"][key] if key in contract["errors"] else
               row["cap"] == baseline[key]["cap"] and row["observed"] == contract["expected"][key]
               and (key != "ordinary" or row["digest"] == baseline[key]["digest"])
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
