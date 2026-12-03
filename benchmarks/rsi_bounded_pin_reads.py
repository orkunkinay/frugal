"""Verify audit read bounds while preserving exact working-file comparisons."""

from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import decode_json
from engine.rsi_verification import FROZEN_INPUTS, SUITES
from scripts import rsi

SUITE = "bounded-worktree-pin-reads"
PROTOCOL = "rsi/bounded-worktree-pin-protocol-v1.json"
HARNESS = "benchmarks/rsi_bounded_pin_reads.py"


def observe(name, state, contract):
    key = contract["target"]
    selected = state if name in ("full", "quick") else dict(state, hypotheses={key: state["hypotheses"][key]})
    tracked = {ROOT / path for item in selected["hypotheses"].values() if "evidence" in item
               for path in (*SUITES[item["suite"]], *FROZEN_INPUTS.get(item["suite"], ()))}
    focus_suite = state["hypotheses"][key]["suite"]
    protocol, runner = SUITES[focus_suite]
    changed_path = {"long-protocol": protocol, "long-runner": runner,
                    "long-fixture": "benchmarks/frozen.py", "same-size-change": protocol}.get(name)
    changed = ROOT / changed_path if changed_path else None
    source = changed.read_bytes() if changed else b""
    extended = source + b"x" * contract["extra_bytes"] if changed is not None else None
    if name == "same-size-change":
        extended = b"x" + source[1:]
    reads = dict(opens=0, delivered=0, unbounded=0, changed_bytes=0, nonexact=0)
    original_open = Path.open

    class Measured:
        def __init__(self, stream, expected, replaced):
            self.stream = stream
            self.expected = expected
            self.replaced = replaced

        def read(self, length=-1):
            data = self.stream.read(length)
            reads["unbounded"] += length < 0
            reads["nonexact"] += length != self.expected + 1
            reads["delivered"] += len(data)
            if self.replaced:
                reads["changed_bytes"] += len(data)
            return data

    @contextmanager
    def counted(path, *args, **kwargs):
        reads["opens"] += 1
        replaced = path == changed
        original_length = len(source) if replaced else path.stat().st_size
        stream = BytesIO(extended) if replaced else original_open(path, *args, **kwargs)
        with stream:
            yield Measured(stream, original_length, replaced)

    def open_path(path, *args, **kwargs):
        return counted(path, *args, **kwargs) if path in tracked else original_open(path, *args, **kwargs)

    with patch.object(Path, "open", open_path):
        result = rsi.audit(selected, verify=name != "quick")
    return dict(result=result, reads=reads, focus_bytes=len(source), full_fixture_bytes=len(extended) if extended else 0)


def measure(contract):
    state = decode_json(rsi.git("show", f"{contract['state_revision']}:rsi/state.json"))
    return {name: observe(name, state, contract) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, expected in contract["expected_issues"].items():
        row, old = rows[name], baseline[name]
        reads, before = row["reads"], old["reads"]
        if not (row["result"] == old["result"] and row["result"]["issues"] == expected
                and reads["nonexact"] == reads["unbounded"] == 0 and reads["opens"] == before["opens"]
                and row["focus_bytes"] == old["focus_bytes"] and row["full_fixture_bytes"] == old["full_fixture_bytes"]):
            return False
        if name in contract["extended"]:
            if not (reads["changed_bytes"] == row["focus_bytes"] + 1 < before["changed_bytes"]
                    and before["changed_bytes"] == old["full_fixture_bytes"]):
                return False
        elif reads["delivered"] != before["delivered"]:
            return False
    return (rows["quick"] == baseline["quick"] and rows["full"]["result"]["checked"] >= contract["minimum_decisions"]
            and baseline["full"]["reads"]["unbounded"] == baseline["full"]["reads"]["opens"] > 0)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
