"""Pass saved reconciliation evidence through the public measured check command."""

from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_meter_window_bounds import METER, case, manifest
from benchmarks.rsi_surrounding_meter_windows import CONTEXT, TARGET, SHAPE, document
from engine.data import as_json, decode_json

SUITE = "reconciled-usage-policy-export"
PROTOCOL = "rsi/reconciled-policy-export-protocol-v1.json"
HARNESS = "benchmarks/rsi_reconciled_policy_export.py"
INPUTS = ("benchmarks/rsi_meter_window_bounds.py", "benchmarks/rsi_surrounding_meter_windows.py")
PRIVATE = "PRIVATE_RECONCILIATION_FIELD"
FINGERPRINT = sha256(b"same observed rows").hexdigest()


def run_cli(*arguments):
    result = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), *map(str, arguments)],
                            capture_output=True, timeout=10)
    return result.returncode, result.stdout, result.stderr


def fixture(name):
    if name.startswith("range-"):
        data = document([(0, 4, 80), (0, 1, 10), (1, 2, 30)])
    elif name == "unbounded":
        data = case("gap")
    elif name in {"conflict", "unavailable", "outside-number-range"}:
        data = (case("cycle") if name == "conflict" else case("no-match") if name == "unavailable" else
                manifest([(0, 2, "1e30"), (2, 4, "1e30")]))
    elif name == "without-workload":
        data = case("overlap-exact")
    else:
        data = document(SHAPE)
    data["required"][METER]["aggregation"] = "intervals"
    if data["window"] == TARGET:
        data["required"][METER]["context_window"] = CONTEXT
    if name != "without-workload":
        data["workload"] = "fixture-window"
    data["access_token"] = PRIVATE
    if name == "invalid-workload":
        data["workload"] = "invalid " + PRIVATE
    elif name == "invalid-output":
        data["output_sha256"] = {"rows": PRIVATE}
    elif name == "match-output":
        data["output_sha256"] = {"rows": FINGERPRINT}
    if name == "cost":
        data["required"]["cost"] = dict(kind="observability", unit="USD", aggregation="intervals", context_window=CONTEXT)
        for snapshot in data["snapshots"]:
            snapshot["usage"]["cost"] = dict(unit="USD", value=0)
    return data


def policy(data, name):
    limits = {"range-pass": 70, "range-unknown": 60, "range-fail": 29, "exact-fail": 49}
    rule = dict(id="requests", metric=METER, unit="count", op="max", limit=limits.get(name, 55), allow_bounded=True)
    result = dict(version=1, scope=data["scope"], constraints=[rule])
    if "workload" in data:
        result["workload"] = data["workload"]
    if name == "cost":
        result["constraints"].append(dict(id="cost", metric="cost", unit="USD", op="max", limit=0))
    if name == "match-output":
        result["match_outputs"] = ["rows"]
    return result


def evaluate(name, available, directory):
    data = fixture(name)
    input_path, export_path, policy_path = (directory / file for file in ("manifest.json", "snapshot.json", "policy.json"))
    input_path.write_text(as_json(data))
    status, ordinary, _ = run_cli("reconcile-usage", input_path)
    if status:
        raise ValueError("ordinary usage reconciliation failed")
    original = decode_json(ordinary)
    row = dict(available=available, ordinary=sha256(ordinary).hexdigest(), ordinary_coverage=original["coverage"])
    if not available:
        return row
    status, output, errors = run_cli("reconcile-usage", input_path, "--measurement")
    row.update(export_status=status, private=PRIVATE.encode() not in output + errors)
    if status:
        return row
    sample = decode_json(output)
    export_path.write_bytes(output)
    policy_path.write_text(as_json(policy(data, name)))
    options = ["--baseline", export_path] if name == "match-output" else []
    status, output, errors = run_cli("check", policy_path, export_path, "--kind", "measured", *options)
    gate = decode_json(output) if status in {0, 1} else {}
    row.update(private=row["private"] and PRIVATE.encode() not in output + errors,
               shape=(sample["version"] == 1 and sample["coverage"] == "partial" and sample["scope"] == data["scope"]
                      and sample["window"] == data["window"] and sample["workload"] == data.get("workload")
                      and sample["kind"] == "measured" and bool(sample["source"])
                      and "cost" not in sample and "pricing" not in sample),
               values=[sample["usage"][METER]["unit"], sample["usage"][METER]["value"],
                       sample.get("usage_bounds", {}).get(METER)],
               gate=[status, [item["status"] for item in gate.get("checks", ())],
                     gate.get("output_match", {}).get("rows")])
    return row


def measure(contract):
    code, help_text, _ = run_cli("reconcile-usage", "--help")
    available = code == 0 and b"--measurement" in help_text
    with TemporaryDirectory() as directory:
        return {name: evaluate(name, available, Path(directory)) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return rows["cost"]["ordinary_coverage"] == baseline["cost"]["ordinary_coverage"] == "complete" and all(
               row["available"] is True and not baseline[key]["available"] and row["private"] is True
               and row["ordinary"] == baseline[key]["ordinary"]
               and row["export_status"] == (2 if key in contract["invalid"] else 0)
               and (key in contract["invalid"] or (row["shape"] is True and row["gate"] == contract["gates"][key]
                    and row["values"] == ["count", *contract["values"][key]]))
               for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
