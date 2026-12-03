"""Check read-only handling of redacted R2 Data Access Log events."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import r2
from engine.data import as_json, decode_json

SUITE = "r2-partial-data-access-evidence"
PROTOCOL = "rsi/r2-data-access-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_access_log.py"
WINDOW = dict(start="2026-12-01T00:00:00Z", end="2026-12-02T00:00:00Z")


def event(action="GetObject", interface="S3", status=200, length=100):
    return dict(action=action, interface=interface, status=status, response_content_length=length)


def fixtures(name):
    events = [event()]
    if name == "mixed":
        events += [event("ListObjectsV2", length=20), event("ListObjectsV1", "API", length=30),
                   event("HeadObject", "Public", 304, 0), event("PutObject", "Workers", None, None),
                   event("DeleteObject", length=5), event("DeleteObjects", length=10)]
    elif name == "none":
        events.clear()
    elif name == "not-modified":
        events = [event(status=304, length=0)]
    elif name == "unknown-action":
        events = [event(action="private-unrecognized")]
    elif name == "unknown-interface":
        events = [event(interface="private-unrecognized")]
    elif name == "nullable":
        events = [event(action=None, interface="Workers", status=None, length=None)]
    elif name == "unsafe-fields":
        events[0]["actor"] = {"accessKeyId": "private-unrecognized"}
    elif name == "failed-billed":
        events = [event(action="PutObject", status=412)]
    elif name == "failed-not-chargeable":
        events = [event(action="PutObject", status=403)]
    elif name == "weird-status":
        events = [event(status=99)]
    elif name == "negative-length":
        events = [event(length=-1)]
    elif name == "fractional-length":
        events = [event(length="0.5")]
    elif name == "too-many":
        events = [event()] * 10001
    elif name == "unknown-multipart-usage":
        events = [event("CreateMultipartUpload"), event("UploadPart"), event("AbortMultipartUpload"),
                  event("DeleteObjectsByPrefix")]
    return dict(version=1, scope="private-scope", account="storage", window=WINDOW, events=events)


def compact(answer):
    usage = {f"storage/{family}_class_{code}": dict(unit="count", value=None)
             for family in ("standard", "infrequent") for code in ("a", "b")}
    return [answer["events"], [answer["action_classes"][key] for key in ("class_a", "class_b", "free_action", "unclassified")],
            [answer["interfaces"][key] for key in ("API", "Public", "S3", "Workers", "unrecognized")],
            answer["not_modified"], answer["status_unavailable"],
            [answer["response_content_length"][key] for key in ("known_nonzero_bytes", "missing_or_zero")],
            answer["coverage"], answer["usage"] == usage, "private-unrecognized" not in as_json(answer)]


def evaluate(name):
    importer = getattr(r2, "access_log_snapshot", None)
    if name == "adaptive-baseline":
        recorded = decode_json((ROOT / "examples/r2-actions.json").read_bytes())
        return decode_json(as_json(r2.operations_snapshot(recorded)).encode())
    if importer is None:
        return None
    params = fixtures(name)
    try:
        answer = compact(importer(params))
    except ValueError:
        return "invalid"
    if name == "cli":
        with TemporaryDirectory(prefix="frugal-r2-access-") as folder:
            path = Path(folder) / "events.json"
            path.write_text(as_json(params), encoding="utf-8")
            out = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), "import-r2-access-log", str(path)],
                                 capture_output=True, timeout=10, check=True)
            if out.stderr or compact(decode_json(out.stdout)) != answer:
                return "cli-mismatch"
    return answer


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (rows["adaptive-baseline"] == baseline["adaptive-baseline"] and all(
        old is None and rows[name] == contract["expected"][name]
        for name, old in baseline.items() if name != "adaptive-baseline"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=("examples/r2-actions.json",))
