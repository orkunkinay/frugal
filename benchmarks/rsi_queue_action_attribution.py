"""Check grouped queue attribution without treating adaptive estimates as invoices."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_queue_analytics_import import DATASET, PRIVATE, fixture
from engine.data import as_json
from engine.queue_analytics import queue_snapshot

SUITE = "cloudflare-queue-action-attribution"
PROTOCOL = "rsi/queue-action-attribution-protocol-v1.json"
HARNESS = "benchmarks/rsi_queue_action_attribution.py"
INPUTS = ("benchmarks/rsi_queue_analytics_import.py",)


def actions(name):
    original = fixture("ordinary")
    if name == "ordinary":
        return original
    if name == "unknown-total":
        original = fixture("missing-operations")
    event_names = ["ReadMessage", "WriteMessage", "DeleteMessage"]
    quantities = [[650000, 11000000], [400000, 3000000], [200000, 2000000]]
    limit = 10
    if name == "under":
        quantities[0][0] = 500000
    elif name == "over":
        quantities[0][0] = 750000
    elif name == "partial-values":
        quantities[0][1] = None
    elif name == "descriptive-null":
        event_names[2] = None
    elif name == "unknown-action":
        event_names[2] = PRIVATE
    elif name == "truncated":
        event_names.pop()
        quantities.pop()
        limit = 2
    elif name == "too-many":
        limit = 1
    elif name == "duplicate":
        event_names[2] = "WriteMessage"
    elif name == "zero":
        original = fixture("zero")
        quantities = [[0, 0]] * 3
    elif name == "empty":
        event_names = quantities = []
    elif name == "missing-limit":
        limit = None
    rows = [{"dimensions": {"actionType": action}, "sum": {"billableOperations": operations, "bytes": totals}}
            for action, (operations, totals) in zip(event_names, quantities, strict=True)]
    if name == "dimensions":
        rows[0]["dimensions"]["queueId"] = PRIVATE
    if name == "category-shape":
        rows[0]["dimensions"]["actionType"] = ["ReadMessage"]
    payload = {"data": {"viewer": {"accounts": [{DATASET: rows}]}}}
    if name == "partial-error":
        payload["errors"] = [{"message": PRIVATE}]
    if limit is not None:
        original["group_limit"] = limit
    original["action_response"] = payload
    return original


def sample(name):
    document = actions(name)
    primary = {key: value for key, value in document.items() if key not in {"group_limit", "action_response"}}
    before = queue_snapshot(primary)
    try:
        report = queue_snapshot(document)
    except ValueError as error:
        return dict(error=str(error), private=PRIVATE not in str(error))
    attribution = report.pop("action_attribution", None)
    if attribution is None:
        return dict(result=None, unchanged=before == report, private=PRIVATE not in as_json(report))
    statuses = attribution["comparison"]
    result = {"statuses": [[statuses[key]["status"], statuses[key]["reported_group_sum"], statuses[key]["difference"]]
                           for key in ("standard_operations", "operation_bytes")],
              "labels": sorted(attribution["actions"]),
              "truncated": attribution["possibly_truncated"],
              "unclassified": attribution["unclassified_groups"]}
    return dict(result=result, unchanged=before == report, private=PRIVATE not in as_json([report, attribution]))


def measure(contract):
    return {name: sample(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row = rows[name]
        if row["private"] is not True:
            return False
        if isinstance(expected, str):
            if row.get("error") != expected:
                return False
            continue
        if row["unchanged"] is not True or row["result"] != expected:
            return False
        if name != "ordinary" and "error" not in baseline[name]:
            return False
    return rows["ordinary"] == baseline["ordinary"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
