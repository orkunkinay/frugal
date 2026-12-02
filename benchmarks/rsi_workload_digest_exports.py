"""Follow reviewed workload fingerprints through both offline measurement exports."""

from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json, decode_json

SUITE = "replay-fingerprint-export-continuity"
PROTOCOL = "rsi/workload-digest-exports-protocol-v1.json"
HARNESS = "benchmarks/rsi_workload_digest_exports.py"
PRIVATE = "UNREVIEWED_REPLAY_CONTEXT"
MATCHED = sha256(b"reviewed synthetic input").hexdigest()
DIFFERENT = sha256(b"other synthetic input").hexdigest()
OUTPUT = sha256(b"same observed outcome").hexdigest()
WINDOW = dict(start="2026-10-01T00:00:00Z", end="2026-10-01T01:00:00Z")
COMMANDS = {"reconcile": "reconcile-usage", "postgres": "import-postgres-plan"}
METERS = {"reconcile": "app/operations", "postgres": "postgres/scan_row_visits_proxy"}


def document(adapter, amount, condition):
    reviewed = dict(version=1, scope="export-fixture", source="offline test", workload="known-input",
                    window=WINDOW, output_sha256={"results": OUTPUT}, access_token=PRIVATE,
                    workload_manifest={"raw": PRIVATE})
    if condition != "absent":
        reviewed["workload_sha256"] = {"matched": MATCHED, "different": DIFFERENT,
                                      "null": None, "invalid": PRIVATE}[condition]
    if adapter == "postgres":
        reviewed["explain"] = [{"Execution Time": "1.2", "Query Text": PRIVATE, "Plan": {
            "Node Type": "Seq Scan", "Actual Rows": 5, "Actual Loops": 1, "Rows Removed by Filter": amount - 5}}]
    else:
        meter = METERS[adapter]
        reviewed["required"] = {meter: dict(kind="observability", unit="count", aggregation="sum")}
        reading = dict(id="one", scope=reviewed["scope"], kind="observability", window=WINDOW,
                       complete=True, usage={meter: dict(unit="count", value=amount)}, workload_sha256=DIFFERENT)
        reviewed["snapshots"] = [reading]
    return reviewed


def invoke(*arguments):
    return subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), *map(str, arguments)],
                          capture_output=True, timeout=10)


def write(path, value):
    path.write_text(as_json(value))
    return path


def evaluate(adapter, condition, root):
    baseline = root / f"{adapter}-baseline.json"
    source = root / f"{adapter}-{condition}-source.json"
    candidate = root / f"{adapter}-{condition}-candidate.json"
    reviewed = document(adapter, 20, condition if condition != "summary" else "matched")
    write(source, reviewed)
    if condition == "summary":
        result = invoke(COMMANDS[adapter], source)
        summary = decode_json(result.stdout)
        return dict(code=result.returncode, private=all(term.encode() not in result.stdout for term in
                                                       (PRIVATE, MATCHED, DIFFERENT, OUTPUT)),
                    summary=sha256(as_json(summary).encode()).hexdigest())
    result = invoke(COMMANDS[adapter], source, "--measurement")
    private = PRIVATE.encode() not in result.stdout + result.stderr and DIFFERENT.encode() not in result.stderr
    if result.returncode:
        return dict(code=result.returncode, private=private, rejected=result.stdout == b"" and
                    b"workload fingerprint requires a lowercase SHA-256 digest or null" in result.stderr)
    exported = decode_json(result.stdout)
    candidate.write_bytes(result.stdout)
    meter = METERS[adapter]
    common = dict(version=1, scope=reviewed["scope"], match_outputs=["results"],
                  constraints=[dict(id="growth", metric=meter, unit="count", op="max_increase", limit=0)])
    if condition != "absent":
        common["match_workload_digest"] = True
    limits = write(root / "policy.json", common)
    verdict = invoke("check", limits, candidate, "--kind", "measured", "--baseline", baseline)
    outcome = decode_json(verdict.stdout)
    match = outcome.get("workload_digest_match")
    allowed = {MATCHED: "match", DIFFERENT: "different", None: "null"}
    field = allowed.get(exported["workload_sha256"], "unexpected") if "workload_sha256" in exported else "absent"
    private = private and all(term.encode() not in verdict.stdout + verdict.stderr
                              for term in (PRIVATE, MATCHED, DIFFERENT, OUTPUT))
    return dict(code=result.returncode, check=verdict.returncode, field=field, match=match, private=private,
                status=outcome["checks"][0]["status"],
                legacy=sha256(as_json({key: value for key, value in exported.items() if key != "workload_sha256"})
                              .encode()).hexdigest())


def measure(contract):
    with TemporaryDirectory(prefix="frugal-replay-exports-") as directory:
        root = Path(directory)
        for adapter, command in COMMANDS.items():
            source = write(root / f"{adapter}-baseline-source.json", document(adapter, 100, "matched"))
            result = invoke(command, source, "--measurement")
            if result.returncode:
                raise ValueError("fixture baseline export failed")
            (root / f"{adapter}-baseline.json").write_bytes(result.stdout)
        return {name: evaluate(*name.split("/", 1), root) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        condition = name.split("/", 1)[1]
        if not row["private"]:
            return False
        if condition == "invalid":
            if row != dict(code=2, private=True, rejected=True) or baseline[name]["code"] != 0:
                return False
        elif condition in ("absent", "summary"):
            if row != baseline[name]:
                return False
        elif (row["code"] != 0 or row["legacy"] != baseline[name]["legacy"]
              or [row["field"], row["match"], row["check"], row["status"]] != contract["expected"][condition]
              or baseline[name]["status"] != "unknown-workload-digest"):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
