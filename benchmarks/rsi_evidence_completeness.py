"""Exercise durable recording when a frozen protocol's required data is missing."""

from copy import deepcopy
import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import git as read_git, run
from engine.data import as_json, decode_json
from scripts import rsi

SUITE = "incomplete-candidate-evidence"
PROTOCOL = "rsi/evidence-completeness-protocol-v1.json"
HARNESS = "benchmarks/rsi_evidence_completeness.py"
FIXTURE = "paired-net-value-scenarios"
FIXTURE_PROTOCOL = "rsi/paired-net-value-protocol-v1.json"
FIXTURE_RUNNER = "benchmarks/rsi_paired_net_value.py"
SNAPSHOT = "99f1ef511df2cb33543235eb61f630e9ee23ec17"


def read(*args, **kwargs):
    return read_git(ROOT, *args, **kwargs)


def fixture():
    state = decode_json(read("show", f"{SNAPSHOT}:rsi/state.json"))
    entry = state["hypotheses"][FIXTURE]
    anchor = entry["protocol_anchor"]
    baseline = entry["baseline_commit"]
    pinned = (FIXTURE_PROTOCOL, FIXTURE_RUNNER, "benchmarks/frozen.py", "engine/git_evidence.py")
    revisions = [f"{anchor}:{path}" for path in pinned]
    revisions.append(f"{baseline}:rsi/evidence/{FIXTURE}-baseline.json")
    revisions.append(f"{SNAPSHOT}:{entry['evidence']}")
    refs = dict(zip(revisions, rsi.frozen_blobs(revisions), strict=True))
    entry["status"] = "queued"
    for key in ("evidence", "evidence_sha256", "experiment_elapsed_ms"):
        del entry[key]
    state["hypotheses"] = {FIXTURE: entry}
    return state, pinned, revisions, refs


def configure(name, revisions, refs):
    protocol_ref, runner_ref, *_, baseline_ref, report_ref = revisions
    protocol, baseline, report = (decode_json(refs[ref]) for ref in (protocol_ref, baseline_ref, report_ref))
    complete = name in {"positive", "unavailable-claimed-pass"}
    control = baseline["rows"]["growth"]
    candidate = report["rows"]["growth"]
    contract = protocol["suites"][FIXTURE]
    scenario = "unknown" if name == "unknown-requirement" else "growth"
    contract["required_evidence"] = {scenario: {"measurements": ["seconds"], "quality_checks": ["output_equal"]}}
    # Legacy accounting treats any false aggregate as rejection, including missing values.
    for row in (control, candidate):
        row.update(seconds="0.25", output_equal=True)
    if name in {"unavailable-candidate", "unavailable-claimed-pass", "quality-fail-with-missing",
                "audit-relabel", "archive-inconclusive", "dirty"}:
        candidate["seconds"] = None
    if name == "unavailable-baseline":
        control["seconds"] = None
    if name == "unknown-quality":
        candidate["output_equal"] = None
    if name == "quality-fail-with-missing":
        candidate["output_equal"] = False
    if name == "bad-control-quality":
        control["output_equal"] = False
    if name == "absent-observation":
        del candidate["seconds"]
    if name == "bad-numeric":
        candidate["seconds"] = "unavailable"
    if name == "quality-type":
        candidate["output_equal"] = "true"
    if name == "dropped-scenario":
        del report["rows"]["mixed"]
    if name == "dirty":
        report["candidate_dirty"] = True
    candidate["correct"] = complete
    report["passed"] = complete
    protocol_data = as_json(protocol).encode()
    fingerprint = hashlib.sha256(protocol_data + refs[runner_ref]).hexdigest()
    for item in (report, baseline):
        item["protocol_digest"] = fingerprint
    return dict(refs, **{protocol_ref: protocol_data, baseline_ref: as_json(baseline).encode(),
                         report_ref: as_json(report).encode()})


def evaluate(name, original):
    original_state, pinned, revisions, initial_refs = original
    state = deepcopy(original_state)
    refs = configure(name, revisions, initial_refs)
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        for path, ref in zip(pinned, revisions):
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_bytes(refs[ref])
        artifact = root / "rsi/evidence/fixture.json"
        artifact.parent.mkdir()
        artifact.write_bytes(refs[revisions[-1]])
        path = root / "rsi/state.json"
        path.write_text(as_json(state))

        def frozen(keys):
            return [refs[key] for key in keys]

        with patch.object(rsi, "ROOT", root), patch.object(rsi, "git", read), patch.object(rsi, "frozen_blobs", frozen):
            try:
                saved = rsi.record(path, FIXTURE, artifact)
            except (KeyError, ValueError):
                return dict(status="invalid", unchanged=state == decode_json(path.read_bytes()))
            persisted = rsi.load_state(path)
            shallow = rsi.audit(persisted)
            deep = rsi.audit(persisted, verify=True)
            row = dict(status=saved["status"], shallow=shallow["pass_"], deep=deep["pass_"], checked=deep["checked"])
            if name == "audit-relabel":
                persisted["hypotheses"][FIXTURE]["status"] = "rejected"
                row["mismatch"] = rsi.audit(persisted, verify=True)["issues"].get(FIXTURE)
            if name == "archive-inconclusive":
                tip = read("rev-parse", "HEAD^{commit}").decode().strip()
                refs[f"{tip}:rsi/state.json"] = path.read_bytes()
                refs[f"{tip}:rsi/evidence/fixture.json"] = artifact.read_bytes()
                row["archived"] = rsi.archive(path, "decision", [FIXTURE])["archived"] == [FIXTURE]
                row["archived"] &= not rsi.load_state(path)["hypotheses"]
            return row


def measure(contract):
    original = fixture()
    return {name: evaluate(name, original) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (all(row["status"] == contract["statuses"][key]
                and (row["unchanged"] is True if row["status"] == "invalid"
                     else row["shallow"] and row["deep"] and row["checked"] == 1) for key, row in rows.items())
            and rows["audit-relabel"]["mismatch"] == "frozen-check-failed"
            and rows["archive-inconclusive"]["archived"] is True
            and all(baseline[key]["status"] == rows[key]["status"] for key in ("positive", "rejected"))
            and baseline["unavailable-candidate"]["status"] == "rejected")


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
