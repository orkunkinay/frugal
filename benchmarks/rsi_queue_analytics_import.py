"""Separate queue Analytics estimates from actual account usage."""

from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "cloudflare-queue-analytics-evidence"
PROTOCOL = "rsi/queue-analytics-import-protocol-v1.json"
HARNESS = "benchmarks/rsi_queue_analytics_import.py"
PRIVATE = "SECRET_RAW_QUEUE_FIELD"
DATASET = "queueMessageOperationsAdaptiveGroups"


def fixture(name):
    row = {"sum": {"billableOperations": 1250000, "bytes": 16000000}}
    accounts = [{DATASET: [row], "queueId": PRIVATE}]
    response = {"data": {"viewer": {"accounts": accounts}}}
    document = dict(version=1, scope="queue-window", account="account-alias",
                    window={"start": "2026-12-01T00:00:00Z", "end": "2026-12-02T00:00:00Z"}, response=response)
    if name == "zero":
        row["sum"] = {"billableOperations": 0, "bytes": 0}
    elif name == "fractional":
        row["sum"] = {"billableOperations": "4.5", "bytes": "10.25"}
    elif name == "missing-bytes":
        del row["sum"]["bytes"]
    elif name == "missing-operations":
        row["sum"]["billableOperations"] = None
    elif name == "dimensions-empty":
        row["dimensions"] = {}
    elif name == "count-only":
        del row["sum"]
        row["count"] = 500
    elif name == "bytes-and-count":
        del row["sum"]["billableOperations"]
        row["count"] = 500
    elif name == "nil-row":
        accounts[0][DATASET] = [None]
    elif name == "empty":
        accounts[0][DATASET] = []
    elif name == "grouped":
        row["dimensions"] = {"actionType": "ReadMessage", "queueId": PRIVATE}
    elif name == "multiple":
        accounts.append({DATASET: [row]})
    elif name == "partial-error":
        response["errors"] = [{"message": PRIVATE}]
    elif name == "long-window":
        document["window"]["end"] = "2027-01-10T00:00:00Z"
    elif name == "negative":
        row["sum"]["billableOperations"] = -1
    elif name == "wrong-envelope":
        document["apiToken"] = PRIVATE
    return document


def display(value):
    return None if value is None else format(Decimal(value).normalize(), "f")


def sample(name, importer):
    document = fixture(name)
    if importer is None:
        return None
    try:
        result = importer(document)
    except (ValueError, KeyError) as error:
        return dict(error=str(error), private=PRIVATE not in str(error))
    return dict(samples=[display(result["estimates"][key]["value"]) for key in ("standard_operations", "operation_bytes")],
                units=[result["estimates"][key]["unit"] for key in ("standard_operations", "operation_bytes")],
                invoices={key: value for key, value in result["usage"].items()},
                coverage=result["coverage"], sampling=result["sampling"], private=PRIVATE not in as_json(result))


def measure(contract):
    try:
        from engine.queue_analytics import queue_snapshot
    except ModuleNotFoundError as error:
        if error.name != "engine.queue_analytics":
            raise
        queue_snapshot = None
    return {name: sample(name, queue_snapshot) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row = rows[name]
        if baseline[name] is not None or row["private"] is not True:
            return False
        if isinstance(expected, str):
            if row.get("error") != expected:
                return False
        elif not (row["samples"] == expected and row["units"] == ["count", "bytes"]
                  and row["invoices"] == contract["invoice"]
                  and row["coverage"] == "partial" and row["sampling"] == "adaptive"):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
