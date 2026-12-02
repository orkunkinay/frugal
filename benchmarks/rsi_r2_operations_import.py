"""Test offline R2 action totals with explicit observation and pricing boundaries."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json, decode_json
from engine.imports import cloudflare_snapshot

SUITE = "r2-action-analytics-import"
PROTOCOL = "rsi/r2-operation-analytics-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_operations_import.py"
DATASET = "r2OperationsAdaptiveGroups"
PRIVATE = "PRIVATE_SOURCE_LABEL_DO_NOT_COPY"
WINDOW = {"start": "2026-11-01T00:00:00Z", "end": "2026-11-03T00:00:00Z"}
CLASSES = ("class_a_attempts", "class_b_attempts", "free_action_attempts", "unclassified_attempts")


def group(action, count, **dimensions):
    return dict(dimensions=dict(actionType=action, **dimensions), sum=dict(requests=count))


def envelope(rows, *, limit=50):
    account = {DATASET: rows}
    return dict(version=1, account="storage", scope="reviewed-asset-traffic", window=WINDOW,
                group_limit=limit, response=dict(data=dict(viewer=dict(accounts=[account])), errors=None))


EXAMPLES = {
    "mixed": envelope([group("ListObjects", 20), group("PutObject", 3), group("HeadObject", 5),
                       group("GetObject", "20.5"), group("DeleteObject", 7)]),
    "unclassified": envelope([group("PutObject", 9), group(PRIVATE, 8), group("GetObject", 4)]),
    "unknown-count": envelope([group("ListObjects", 10), group("PutObject", None), group("GetObject", 5)]),
    "empty": envelope([]),
    "actual-zero": envelope([group("GetObject", 0)]),
    "at-limit": envelope([group("PutObject", 2), group("GetObject", 7)], limit=2),
    "missing-action": envelope([group(None, 9), group("GetObject", 4)]),
    "duplicate": envelope([group("GetObject", 3), group("GetObject", 5)]),
    "bad-limit": envelope([], limit=0),
    "over-limit": envelope([group("GetObject", 3), group("PutObject", 5)], limit=1),
    "bad-count": envelope([group("PutObject", -5)]),
    "wide-window": dict(envelope([]), window=dict(WINDOW, end="2026-12-04T00:00:00Z")),
    "max-window": dict(envelope([group("HeadObject", 9)]), window=dict(WINDOW, end="2026-12-02T00:00:00Z")),
    "extra-dimension": envelope([group("HeadObject", 9, bucketName=PRIVATE)]),
    "graphql-errors": dict(envelope([]), response=dict(errors=[dict(message=PRIVATE)])),
    "another-account": dict(envelope([]), response=dict(data=dict(viewer=dict(accounts=[{}, {}])))),
}


def legacy():
    rows = [dict(sum=dict(requests=100, errors=2, subrequests=18))]
    value = dict(version=1, account="edge", scope="worker-requests", window=WINDOW,
                 response=dict(data=dict(viewer=dict(accounts=[dict(workersInvocationsAdaptive=rows)]))))
    return sha256(as_json(cloudflare_snapshot(value)).encode()).hexdigest()


def observe(convert, raw):
    original = deepcopy(raw)
    try:
        report = convert(raw)
    except ValueError as error:
        return dict(available=True, error=str(error), private=PRIVATE not in str(error), unchanged=raw == original)
    pricing_safe = (report["kind"] == "observability" and report["coverage"] == "partial"
                    and report["sampling"] == "adaptive" and "cost" not in report
                    and set(report["usage"]) == {f"storage/{family}_class_{code}"
                                                for family in ("standard", "infrequent") for code in ("a", "b")}
                    and all(value == dict(unit="count", value=None) for value in report["usage"].values()))
    valid_window = report["window"] == raw["window"] and report["scope"] == raw["scope"]
    values = [[report["estimates"][key]["value"], report["estimates"][key]["known_value"]] for key in CLASSES]
    row = dict(available=True, error=None, private=PRIVATE not in as_json(report), unchanged=raw == original,
               partial=pricing_safe, scoped=valid_window, totals=values, truncated=report["possibly_truncated"],
               unclassified=report["unclassified_groups"], missing=report["missing_request_groups"],
               operations=report["actions"])
    return decode_json(as_json(row).encode())


def measure(contract):
    try:
        from engine.r2 import operations_snapshot
    except ModuleNotFoundError as error:
        if error.name != "engine.r2":
            raise
        operations_snapshot = None
    rows = {name: observe(operations_snapshot, EXAMPLES[name]) if operations_snapshot else {"available": False}
            for name in contract["scenarios"] if name != "workers"}
    rows["workers"] = legacy()
    return rows


def compare(rows, baseline, contract):
    if rows["workers"] != baseline["workers"]:
        return False
    for name, row in rows.items():
        if name == "workers":
            continue
        if not (baseline[name] == {"available": False} and row["available"] is True and
                row["private"] is row["unchanged"] is True and row["error"] == contract["errors"].get(name)):
            return False
        if row["error"] is None:
            expected = contract["expected"][name]
            if not (row["scoped"] is row["partial"] is True and
                    [row["totals"], row["truncated"], row["unclassified"], row["missing"], row["operations"]] == expected):
                return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
