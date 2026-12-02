"""Check that slow verification does not serialize unrelated checkpoint writes."""

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from contextlib import contextmanager
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from threading import Event, local
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from scripts import rsi

SUITE = "short-recording-critical-section"
PROTOCOL = "rsi/record-lock-duration-protocol-v1.json"
HARNESS = "benchmarks/rsi_record_lock_duration.py"


def fixture(root, name):
    evidence = root / "rsi" / "evidence"
    evidence.mkdir(parents=True)
    state_path = evidence.parent / "state.json"
    entries = {key: dict(status="queued", suite="local-fixture") for key in ("first", "second")}
    if name == "explicit-anchor":
        entries["first"]["protocol_anchor"] = "d" * 40
    state_path.write_text(as_json(dict(version=1, protocol_anchor="a" * 40, hypotheses=entries)))
    artifacts = {key: evidence / f"{key}.json" for key in entries}
    for path in artifacts.values():
        path.write_text(as_json(dict(version=1, suite="local-fixture", passed=True,
                                    candidate_dirty=False, elapsed_ms=20)))
    return state_path, artifacts


def stress(name, root):
    root = root.resolve()
    path, artifacts = fixture(root, name)
    original_lock = rsi.writable_state
    thread = local()
    checked_while_locked = []
    verifying, release = Event(), Event()

    @contextmanager
    def tracked_lock(target):
        with original_lock(target) as locked:
            thread.locked = True
            try:
                yield locked
            finally:
                thread.locked = False

    def verify(state, evidence, entry):
        checked_while_locked.append(getattr(thread, "locked", False))
        if thread.first:
            verifying.set()
            if not release.wait(5):
                raise TimeoutError("verification barrier did not release")
            if name == "failed":
                raise ValueError("fixture verification failed")
        return evidence["passed"]

    def record(key, *, first):
        thread.first = first
        try:
            return rsi.record(path, key, artifacts[key])["status"]
        except ValueError as error:
            return f"error: {error}"

    def competing():
        if name == "artifact-changed":
            with artifacts["first"].open("a") as handle:
                handle.write("\n")
            return "mutated"
        if name in {"anchor-changed", "explicit-anchor", "entry-changed", "other-entry"}:
            with rsi.writable_state(path) as target:
                data = rsi.load_state(target)
                entries = data["hypotheses"]
                if entries["first"]["status"] != "queued":
                    return "unchanged"
                if name in {"anchor-changed", "explicit-anchor"}:
                    data["protocol_anchor"] = "b" * 40
                elif name == "entry-changed":
                    entries["first"]["baseline_commit"] = "c" * 40
                else:
                    entries["second"]["estimate"] = {"seconds": 4}
                rsi.replace_document(target, data)
                return "mutated"
        return record("first" if name == "duplicate" else "second", first=False)

    with patch.object(rsi, "ROOT", root), patch.object(rsi, "writable_state", tracked_lock), patch.object(rsi, "verdict", verify):
        with ThreadPoolExecutor(max_workers=2) as workers:
            left = workers.submit(record, "first", first=True)
            try:
                if not verifying.wait(5):
                    raise TimeoutError("first verification did not start")
                right = workers.submit(competing)
                try:
                    right.result(timeout=.35)
                    competing_completed = True
                except TimeoutError:
                    competing_completed = False
            finally:
                release.set()
            outcomes = [left.result(timeout=5), right.result(timeout=5)]
        state = rsi.load_state(path)
        problems = rsi.audit(state)["issues"]
    entries = state["hypotheses"]
    return dict(results=outcomes, early=competing_completed, checked_locked=sum(checked_while_locked),
                verdicts=len(checked_while_locked), audit=problems,
                statuses=[entries[key]["status"] for key in ("first", "second")],
                other_updated="estimate" in entries["second"])


def measure(contract):
    with TemporaryDirectory(prefix="frugal-rsi-writers-") as directory:
        return {name: stress(name, Path(directory) / name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return rows == contract["improved"] and baseline == contract["old"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
