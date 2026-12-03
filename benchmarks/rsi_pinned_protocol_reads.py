"""Measure verification work and preserve verdicts when parsing pinned protocol bytes."""

from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import decode_json
from engine.rsi_verification import SUITES
from scripts import rsi

SUITE = "single-read-pinned-protocol"
PROTOCOL = "rsi/pinned-protocol-reads-v1.json"
HARNESS = "benchmarks/rsi_pinned_protocol_reads.py"


def observe(name, state, contract):
    target = contract["target"]
    selected = state if name in {"quick", "full"} else dict(state, hypotheses={target: state["hypotheses"][target]})
    paths = {ROOT / SUITES[record["suite"]][0] for record in selected["hypotheses"].values() if "evidence" in record}
    altered = ROOT / SUITES[state["hypotheses"][target]["suite"]][0]
    reads = dict(opens=0, bytes=0)
    original_open = Path.open

    class Recorded:
        def __init__(self, stream):
            self.stream = stream

        def read(self, *args, **kwargs):
            buf = self.stream.read(*args, **kwargs)
            reads["bytes"] += len(buf)
            return buf

    @contextmanager
    def tracked(path, *args, **kwargs):
        reads["opens"] += 1
        stream = BytesIO(b"unavailable fixture") if name == "changed-worktree" and path == altered else original_open(path, *args, **kwargs)
        with stream:
            yield Recorded(stream)

    def open_path(path, *args, **kwargs):
        return tracked(path, *args, **kwargs) if path in paths else original_open(path, *args, **kwargs)

    with patch.object(Path, "open", open_path):
        result = rsi.audit(selected, verify=name != "quick")
    return dict(result=result, reads=reads, tracked_protocols=len(paths))


def measure(contract):
    state = decode_json(rsi.git("show", f"{contract['state_revision']}:rsi/state.json"))
    return {name: observe(name, state, contract) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    if not all(rows[name]["result"] == baseline[name]["result"] and rows[name]["result"]["issues"] == issues
               and rows[name]["tracked_protocols"] == baseline[name]["tracked_protocols"]
               for name, issues in contract["expected_issues"].items()):
        return False
    return (
        all(rows[name] == baseline[name] for name in ("quick", "changed-worktree"))
        and rows["quick"]["reads"] == dict(opens=0, bytes=0)
        and rows["changed-worktree"]["reads"]["opens"] == 1
        and rows["full"]["result"]["checked"] >= contract["minimum_decisions"]
        and all(rows[name]["reads"]["opens"] == rows[name]["result"]["checked"]
                and rows[name]["reads"]["opens"] * 2 == baseline[name]["reads"]["opens"]
                and rows[name]["reads"]["bytes"] * 2 == baseline[name]["reads"]["bytes"] for name in ("full", "single"))
    )


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
