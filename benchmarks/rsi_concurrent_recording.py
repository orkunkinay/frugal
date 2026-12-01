"""Verify local experiment recording under coordinated overlapping writers."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, local
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts import rsi

PROTOCOL = "rsi/recording-concurrency-protocol-v1.json"
HARNESS = "benchmarks/rsi_concurrent_recording.py"
KEYS = ("focus-scan", "responsive-forecast")
EXPECTED = {
    "different-decisions": {"results": ["accepted", "rejected"], "active": ["accepted", "rejected"]},
    "same-decision": {"results": ["accepted", "error"], "active": ["accepted", "queued"]},
    "first-writer-fails": {"results": ["error", "rejected"], "active": ["queued", "rejected"]},
}


def evaluate(name):
    state = rsi.load_state(ROOT / "rsi/state.json")
    state["hypotheses"] = {key: deepcopy(state["hypotheses"][key]) for key in KEYS}
    artifacts = [ROOT / state["hypotheses"][key]["evidence"] for key in KEYS]
    for entry in state["hypotheses"].values():
        entry["status"] = "queued"
    original_load, original_verdict = rsi.load_state, rsi.verdict
    thread = local()
    waiting, second_read = Event(), Event()

    def read(path):
        current = original_load(path)
        if thread.index == 1:
            second_read.set()
        return current

    def evaluate_report(*args):
        if thread.index == 0:
            waiting.set()
            second_read.wait(0.4)
            if name == "first-writer-fails":
                raise ValueError("simulated failure before replacement")
        return original_verdict(*args)

    def record(path, index):
        thread.index = index
        selected = 0 if name == "same-decision" else index
        try:
            return rsi.record(path, KEYS[selected], artifacts[selected])["status"]
        except ValueError:
            return "error"

    with TemporaryDirectory() as directory:
        path = Path(directory) / "state.json"
        path.write_text(as_json(state), encoding="utf-8")
        with patch("scripts.rsi.load_state", new=read), patch("scripts.rsi.verdict", new=evaluate_report):
            with ThreadPoolExecutor(max_workers=2) as workers:
                first = workers.submit(record, path, 0)
                if not waiting.wait(5):
                    raise TimeoutError("first writer did not reach the controlled barrier")
                second = workers.submit(record, path, 1)
                results = [first.result(timeout=10), second.result(timeout=10)]
        active = [original_load(path)["hypotheses"][key]["status"] for key in KEYS]
    return dict(results=results, active=active)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["concurrent-recording"]["scenarios"]
    started = perf_counter()
    rows = {name: dict(expected=EXPECTED[name], observed=evaluate(name)) for name in names}
    passed = None if args.baseline_only else all(row["expected"] == row["observed"] for row in rows.values())
    print(as_json(dict(version=1, suite="concurrent-recording", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
