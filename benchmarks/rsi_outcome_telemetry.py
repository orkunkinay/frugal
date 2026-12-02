"""Compare optional detail at the end of a request with whole-request head sampling."""

from gzip import compress
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "outcome-aware-optional-telemetry"
PROTOCOL = "rsi/outcome-telemetry-protocol-v1.json"
HARNESS = "benchmarks/rsi_outcome_telemetry.py"
SLOW_MS = 250


def job(index, *, status=200, elapsed=15, retried=False, audited=False, selected=False, size=512):
    return dict(index=index, status=status, elapsed=elapsed, audited=audited, retried=retried,
                selected=selected, size=size)


def fixture(name):
    if name == "mostly-healthy":
        return [job(i, status=503 if i in {1, 11} else 200, selected=i % 10 == 0) for i in range(30)]
    if name == "all-failed":
        return [job(i, status=500, selected=i % 5 == 0) for i in range(20)]
    if name == "protected-success":
        return [job(0, audited=True), job(1, elapsed=250), job(2, retried=True),
                job(3, elapsed=249), job(4, selected=True)]
    if name == "unknown-status":
        return [job(0, status=None), job(1, elapsed=None), job(2)]
    if name == "same-output":
        return [job(0, selected=True, size=321), job(1, selected=True, size=812)]
    if name == "tiny-details":
        return [job(index, selected=index % 2 == 0, size=0) for index in range(7)]
    return []


def encode(event):
    return json.dumps(event, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode("utf-8")


def replay(jobs, mode, select=None):
    records = []
    required = set()
    selected_optional = set()
    response = []
    calls = 0
    for info in jobs:
        index, status, elapsed = (info[key] for key in ("index", "status", "elapsed"))
        logical = {"request": index, "status": status, "body_bytes": 128 if status == 200 else 16}
        response.append(logical)
        summary = encode(dict(kind="summary", event=logical, elapsed=elapsed))
        protective = (info["audited"] or info["retried"] or status is None or elapsed is None
                      or status >= 500 or elapsed >= SLOW_MS)
        if protective:
            required.add(index)
        elif info["selected"]:
            selected_optional.add(index)
        audit = encode(dict(kind="audit", request=index, action="verified")) if info["audited"] else None

        def render():
            nonlocal calls
            calls += 1
            return encode(dict(kind="detail", request=index, text="réponse:" + str(index) + "x" * info["size"]))

        if mode == "outcome":
            detail = select(render, status=status, elapsed=elapsed, retried=info["retried"],
                            audited=info["audited"], sample=info["selected"], threshold=SLOW_MS)
        else:
            detail = render()
        if mode == "whole-head" and not info["selected"]:
            continue
        records.append((index, summary, audit, detail))
    batch = b"\n".join(item for row in records for item in row[1:] if item is not None)
    mandatory = b"\n".join(item for index, summary, audit, detail in records
                           for item in (summary, audit, detail if index in required else None) if item is not None)
    sampled = b"\n".join(detail for index, _, _, detail in records
                         if index in selected_optional and detail is not None)
    return dict(encoded_calls=calls, rows=len(records),
                audit=[index for index, _, event, _ in records if event is not None],
                critical=[index for index, _, _, detail in records if detail is not None and index in required],
                optional=[index for index, _, _, detail in records if detail is not None and index not in required],
                required=sorted(required), optional_target=sorted(selected_optional),
                mandatory_digest=sha256(mandatory).hexdigest(), sampled_digest=sha256(sampled).hexdigest(),
                bytes=len(batch), gzip_bytes=len(compress(batch, mtime=0)),
                response=sha256(as_json(response).encode()).hexdigest(),
                records=sha256(batch).hexdigest())


def actual(jobs, select):
    return dict(eager=replay(jobs, "eager"), head=replay(jobs, "whole-head"),
                outcome=replay(jobs, "outcome", select) if select is not None else None)


def matches(rows):
    old, new = rows["eager"], rows["outcome"]
    if new is None:
        return False
    return (new["rows"] == old["rows"] and new["response"] == old["response"]
            and new["critical"] == old["required"] and new["audit"] == old["audit"]
            and new["optional"] == old["optional_target"] and new["bytes"] <= old["bytes"]
            and new["mandatory_digest"] == old["mandatory_digest"]
            and new["sampled_digest"] == old["sampled_digest"]
            and new["encoded_calls"] == len(new["critical"]) + len(new["optional"]))


def generated(trials, select):
    random = Random(8264)
    verified = won = head_losses = 0
    controls = []
    for _ in range(trials):
        workload = [job(index, status=random.choice((200, 200, 200, 400, 500, None)),
                        elapsed=random.choice((10, 50, 249, 250, 1000, None)),
                        retried=random.randrange(8) == 0, audited=random.randrange(15) == 0,
                        selected=random.randrange(5) == 0, size=random.randrange(800))
                    for index in range(random.randrange(0, 25))]
        rows = actual(workload, select)
        eager, head, new = map(rows.get, ("eager", "head", "outcome"))
        verified += matches(rows)
        won += new is not None and new["bytes"] < eager["bytes"]
        head_losses += eager["critical"] != head["critical"] or eager["audit"] != head["audit"]
        controls.append([eager["records"], head["records"], len(workload)])
    return dict(cases=trials, verified=verified, reductions=won, head_losses=head_losses,
                controls=sha256(as_json(controls).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.outcome_telemetry import optional_detail
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.outcome_telemetry":
            raise
        optional_detail = None
    results = {name: actual(fixture(name), optional_detail) for name in contract["encoded_calls"]}
    results["seeded"] = generated(contract["trials"], optional_detail)
    return results


def compare(rows, baseline, contract):
    for name, calls in contract["encoded_calls"].items():
        row, old = rows[name], baseline[name]
        if (old["outcome"] is not None or row["eager"] != old["eager"] or row["head"] != old["head"]
                or not matches(row) or row["outcome"]["encoded_calls"] != calls):
            return False
    for name in contract["identical"]:
        if rows[name]["outcome"]["records"] != rows[name]["eager"]["records"]:
            return False
    sample = rows["mostly-healthy"]
    row, previous = rows["seeded"], baseline["seeded"]
    return (100 * sample["outcome"]["bytes"] <= 50 * sample["eager"]["bytes"]
            and sample["head"]["critical"] == [] and sample["outcome"]["critical"] == [1, 11]
            and row["cases"] == row["verified"] == contract["trials"] and row["controls"] == previous["controls"]
            and row["head_losses"] == previous["head_losses"] >= contract["minimum_head_losses"]
            and row["reductions"] >= contract["minimum_reductions"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
