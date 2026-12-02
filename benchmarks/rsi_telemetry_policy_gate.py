"""Exercise a projected savings claim against measured diagnostic coverage."""

from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.outcome_telemetry import optional_detail
from benchmarks.frozen_checked import run
from benchmarks.rsi_outcome_telemetry import fixture, replay
from engine.data import as_json, load
from engine.measurement import measurement
from engine.policy import check

SUITE = "measured-telemetry-quality-policy"
PROTOCOL = "rsi/telemetry-policy-gate-protocol-v1.json"
HARNESS = "benchmarks/rsi_telemetry_policy_gate.py"
INPUTS = ("benchmarks/rsi_outcome_telemetry.py", "benchmarks/fixtures/outcome_telemetry.py")
POLICY = ROOT / "examples/telemetry-policy.json"
SCOPE = "illustrative-telemetry"
WORKLOAD = "order-detail"


def snapshot(jobs, data, *, field="bytes"):
    return dict(version=1, scope=SCOPE, workload=WORKLOAD, source="controlled local replay",
                window={"start": "2026-12-02T00:00:00Z", "end": "2026-12-02T00:01:00Z"},
                usage={"requests": dict(unit="count", value=len(jobs)),
                       "log_bytes": dict(unit="bytes", value=data[field])},
                workload_sha256=sha256(as_json(jobs).encode()).hexdigest(),
                output_sha256={"diagnostics": data["mandatory_digest"], "responses": data["response"]})


def inputs(name):
    base = fixture("empty" if name == "empty" else "mostly-healthy")
    if name == "missing-audit":
        base[1]["audited"] = True
    current = [dict(item) for item in base]
    if name == "missing-audit":
        current[1]["audited"] = False
    elif name in {"approval-head", "wider-detail", "wrong-measurement-boundary"}:
        for item in current:
            if item["selected"]:
                item["size"] = 6500 if name == "approval-head" else 10500
    elif name == "changed-workload":
        current[3]["size"] += 1
    incoming = current if name == "changed-workload" else base
    method = "whole-head" if name in {"head", "approval-head"} else "outcome"
    measured = replay(current, method, optional_detail)
    baseline = snapshot(base, replay(base, "eager"))
    actual = snapshot(incoming, measured, field="gzip_bytes" if name == "wrong-measurement-boundary" else "bytes")
    if name == "missing-digest":
        del actual["output_sha256"]["diagnostics"]
    if name == "changed-window":
        actual["window"]["end"] = "2026-12-02T00:02:00Z"
    return baseline, actual, measured


def outcome(policy, before, after, name):
    policy = dict(policy)
    if name == "approval-head":
        policy["exceptions"] = {"log-regression": {
            "bound": 500, "approval": "synthetic-review", "reason": "exercise exception", "expires": "2026-12-02",
        }}
    result = check(policy, measurement(after), measurement(before), "2026-12-02")
    serialized = as_json(result)
    sensitive = [before["workload_sha256"], after["workload_sha256"],
                 *before["output_sha256"].values(), *after["output_sha256"].values()]
    return dict(verdict=result["pass_"], checks=[item["status"] for item in result["checks"]],
                outputs=result.get("output_match"), workload=result.get("workload_digest_match"),
                private=all(value not in serialized for value in sensitive))


def measure(contract):
    policy = load(POLICY) if POLICY.exists() else None
    unguarded = dict(version=1, scope=SCOPE, workload=WORKLOAD, constraints=[
        dict(id="log-budget", metric="log_bytes", unit="bytes", op="max", limit=20000),
        dict(id="log-regression", metric="log_bytes", unit="bytes", op="max_increase", limit=0),
    ])
    results = {}
    for name in contract["scenarios"]:
        before, after, measured = inputs(name)
        results[name] = dict(basic=outcome(unguarded, before, after, name),
                             guarded=outcome(policy, before, after, name) if policy else None,
                             byte_evidence=[before["usage"]["log_bytes"]["value"], measured["bytes"],
                                            after["usage"]["log_bytes"]["value"]])
    return results


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row, old = rows[name], baseline[name]
        guarded = row["guarded"]
        if (guarded is None or old["guarded"] is not None or not guarded["private"]
                or row["basic"] != old["basic"] or row["byte_evidence"] != old["byte_evidence"]
                or [row["basic"]["verdict"], guarded["verdict"], guarded["workload"], guarded["outputs"]["diagnostics"]]
                != expected):
            return False
    return (rows["safe"]["byte_evidence"] == [19437, 5353, 5353]
            and rows["approval-head"]["basic"]["checks"] == rows["approval-head"]["guarded"]["checks"]
            == ["pass", "exception"]
            and rows["wrong-measurement-boundary"]["byte_evidence"][1] > 20000
            and rows["wrong-measurement-boundary"]["byte_evidence"][2] < 20000)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
