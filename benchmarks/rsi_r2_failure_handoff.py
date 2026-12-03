"""Check scoped offline ingestion of reviewed R2 physical failure counts."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_r2_access_log import fixtures
from engine.data import as_json, decode_json
from engine.r2 import access_log_snapshot

SUITE = "r2-response-failure-handoff"
PROTOCOL = "rsi/r2-failure-handoff-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_failure_handoff.py"
INPUTS = ("benchmarks/rsi_r2_access_log.py",)


def failure(action, status, code, count):
    return dict(action=action, status=status, error_code=code, count=count)


def input_for(name):
    document = fixtures("mixed")
    if name == "legacy":
        return document
    evidence = {key: document[key] for key in ("scope", "account", "window")}
    groups = [failure("PutObject", 412, "PreconditionFailed", 15),
              failure("PutObject", 400, "BadDigest", 3),
              failure("PutObject", 403, "AccessDenied", 12),
              failure("PutObject", 500, "private-label", 2)]
    if name == "no-access-events":
        document["events"] = []
    if name == "window-mismatch":
        evidence["window"] = dict(evidence["window"], end="2026-12-03T00:00:00Z")
    elif name == "account-mismatch":
        evidence["account"] = "different-account"
    elif name == "scope-mismatch":
        evidence["scope"] = "different-bucket"
    elif name == "extra-fields":
        groups[0]["accessKeyId"] = "private-label"
    elif name == "negative":
        groups[0]["count"] = -1
    elif name == "fractional":
        groups[0]["count"] = "0.01"
    elif name == "duplicate":
        groups.append(dict(groups[0], count=1))
    elif name == "success-response":
        groups[0]["status"] = 200
    elif name == "unknown-code":
        groups = [failure("PutObject", 403, None, 10)]
    elif name == "unknown-action":
        groups = [failure("CopyObject", 412, "PreconditionFailed", 10)]
    elif name == "large-group":
        groups = [failure("PutObject", 412, "PreconditionFailed", "999999999999")]
    elif name == "empty-groups":
        groups = []
    document["failure_responses"] = dict(evidence, groups=groups)
    return document


def evaluate(name):
    document = input_for(name)
    try:
        result = access_log_snapshot(document)
    except ValueError:
        return "invalid"
    if name == "legacy":
        return decode_json(as_json(result).encode())
    if name == "cli":
        with TemporaryDirectory(prefix="frugal-r2-failure-export-") as folder:
            path = Path(folder) / "logs.json"
            path.write_text(as_json(document), encoding="utf-8")
            output = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), "import-r2-access-log", str(path)],
                                    capture_output=True, timeout=10, check=True)
            if decode_json(output.stdout) != result or output.stderr:
                return "cli-mismatch"
    ordinary = access_log_snapshot({key: value for key, value in document.items() if key != "failure_responses"})
    private = "private-label" not in as_json(result)
    result = dict(result)
    failures = result.pop("failure_evidence")
    counts = [failures[key] for key in ("physical_responses", "documented_class_a", "authentication_excluded", "unresolved")]
    return [counts, result == ordinary, result["coverage"], private]


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (rows["legacy"] == baseline["legacy"] and all(baseline[name] == "invalid" and rows[name] == expected
            for name, expected in contract["expected"].items()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
