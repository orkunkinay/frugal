"""Measure disjoint reconciliation work with fixed serialized-result controls."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
from statistics import median
import sys
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_meter_window_bounds import METER, case, manifest
from engine import reconciliation
from engine.data import as_json

SUITE = "disjoint-window-solver-bypass"
PROTOCOL = "rsi/disjoint-window-speed-protocol-v1.json"
HARNESS = "benchmarks/rsi_disjoint_window_speed.py"
INPUTS = ("benchmarks/rsi_meter_window_bounds.py",)


def fixture(name):
    if name == "many-meters":
        result = manifest([(index, index + 1, "1.0005" if index % 3 else 5) for index in range(40)], hours=40)
        for index in range(99):
            meter = f"app/other-{index:02}"
            result["required"][meter] = deepcopy(result["required"][METER])
            for pos, snapshot in enumerate(result["snapshots"]):
                snapshot["usage"][meter] = dict(unit="count", value=pos + index)
    elif name == "padded-zero":
        result = manifest([(0, 1, "0.000000"), (1, 2, "30.0"), (2, 3, "0.0000"), (3, 4, "0.00")])
    elif name == "padded-gap":
        result = manifest([(0, 1, "30.0"), (2, 3, "0.000000"), (3, 4, "0.00")])
    elif name == "all-zero":
        result = manifest([(0, 2, "-0.0"), (2, 4, "0.00000")])
    elif name in {"exact-legacy", "sum-legacy"}:
        result = manifest([(0, 4, 90)]) if name == "exact-legacy" else case("disjoint")
        result["required"][METER]["aggregation"] = "exact" if name == "exact-legacy" else "sum"
        return result
    else:
        result = case(name)
    for requirement in result["required"].values():
        requirement["aggregation"] = "intervals"
    return result


def measure(contract):
    rows = {}
    for name in contract["scenarios"]:
        document = fixture(name)
        with patch.object(reconciliation, "shortest_constraints", wraps=reconciliation.shortest_constraints) as shortest:
            report = reconciliation.reconcile(document)
            graph_calls = shortest.call_count
        samples = []
        for _ in range(contract["repetitions"]):
            start = perf_counter_ns()
            reconciliation.reconcile(document)
            samples.append(perf_counter_ns() - start)
        rows[name] = dict(digest=sha256(as_json(report).encode()).hexdigest(), graph_calls=graph_calls,
                          status=report["meters"][METER]["status"], meters=len(report["meters"]),
                          median_ns=median(samples), sample_count=len(samples))
    return rows


def compare(rows, baseline, contract):
    return all(row["digest"] == baseline[key]["digest"] and row["meters"] == baseline[key]["meters"]
               and row["status"] == baseline[key]["status"] and row["sample_count"] == contract["repetitions"]
               and (row["graph_calls"] == 0 and baseline[key]["graph_calls"] == 2 * row["meters"]
                    if key in contract["disjoint"] else row["graph_calls"] == baseline[key]["graph_calls"])
               and row["median_ns"] > 0 for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
