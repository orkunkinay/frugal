"""Count repeated immutable pin comparisons while preserving live audit verdicts."""

from collections import Counter
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import decode_json
from engine import rsi_verification as verifier
from scripts import rsi

SUITE = "shared-verified-worktree-pin-reads"
PROTOCOL = "rsi/audit-shared-worktree-protocol-v1.json"
HARNESS = "benchmarks/rsi_audit_shared_worktree_reads.py"


def measure_audit(name, contract):
    state = decode_json(rsi.git("show", f"{contract['state_commit']}:rsi/state.json"))
    if name == "small":
        state["hypotheses"] = dict(list(state["hypotheses"].items())[:3])
    active = {key: entry for key, entry in state["hypotheses"].items() if entry["status"] != "queued"}
    affected = {key for key, entry in active.items() if contract["changed_path"] in verifier.FROZEN_INPUTS.get(entry["suite"], ())}
    read = verifier.matches_worktree_pin
    sizes = Counter()
    changes = 0

    def counted(path, pinned):
        nonlocal changes
        relative = path.relative_to(ROOT).as_posix()
        sizes[relative] += len(pinned) + 1
        if relative == contract["changed_path"]:
            changes += 1
            if name == "already-changed" or (name == "changes-after-first-read" and changes > 1):
                return False
        return read(path, pinned)

    with patch.object(verifier, "matches_worktree_pin", side_effect=counted) as opens:
        outcome = rsi.audit(state, verify=name != "quick")
        reads = opens.call_count
    return dict(audit=outcome, capped_bytes=sum(sizes.values()), reads=reads, shared_reads=changes,
                affected_checked=len(affected), affected_failed=len(affected.intersection(outcome["issues"])))


def handle_sample():
    reader_type = getattr(verifier, "AuditWorktreePins", None)
    if reader_type is None:
        return None
    with TemporaryDirectory(prefix="frugal-audit-pins-") as folder:
        root = Path(folder)
        path = root / "shared.py"
        path.write_bytes(b"frozen-original")
        local = reader_type(root, ["shared.py"])
        first = local(path, b"frozen-original")
        same = local(path, b"frozen-original")
        wrong_blob = local(path, b"changed-working")
        before = local.still_current()
        path.write_bytes(b"changed-working")
        after = local.still_current()
    return [first, same, wrong_blob, before, after]


def measure(contract):
    return {name: handle_sample() if name == "snapshot" else measure_audit(name, contract) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    clean, previous = rows["clean"], baseline["clean"]
    changed, old_changed = rows["already-changed"], baseline["already-changed"]
    mutation = rows["changes-after-first-read"]
    return (clean["audit"] == previous["audit"] and clean["audit"]["pass_"]
            and clean["reads"] <= previous["reads"] - contract["minimum_reads_saved"]
            and clean["capped_bytes"] < previous["capped_bytes"] and clean["shared_reads"] == 2
            and changed["audit"] == old_changed["audit"] and changed["affected_failed"] == changed["affected_checked"]
            and mutation["audit"] == changed["audit"] and mutation["affected_failed"] == mutation["affected_checked"]
            and baseline["changes-after-first-read"]["affected_failed"] < mutation["affected_failed"]
            and all(rows[name] == baseline[name] for name in ("quick", "small"))
            and baseline["snapshot"] is None and rows["snapshot"] == [True, True, False, True, False])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
