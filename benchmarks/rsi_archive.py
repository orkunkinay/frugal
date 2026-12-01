"""Verify reversible, selected archives using temporary Git repositories."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts import rsi

PROTOCOL = "rsi/archive-protocol-v1.json"
HARNESS = "benchmarks/rsi_archive.py"
REPORT = "rsi/evidence/result.json"
PASS = {"committed-decision", "committed-lesson"}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL, timeout=15)


def fixture(root, name):
    (root / "rsi/evidence").mkdir(parents=True)
    git(root, "init")
    artifact = root / REPORT
    artifact.write_text('{"version":1,"suite":"example","candidate_dirty":false,"passed":true}\n')
    label = "lesson" if name == "committed-lesson" else "decision"
    collection = "entries" if label == "lesson" else "hypotheses"
    filename = "rsi/knowledge.json" if label == "lesson" else "rsi/state.json"
    path = root / filename
    checksum = "0" * 64 if name == "wrong-committed-checksum" else hashlib.sha256(artifact.read_bytes()).hexdigest()
    decision = dict(status="queued" if name == "queued-decision" else "accepted", evidence=REPORT,
                    evidence_sha256=checksum, suite="example")
    if label == "lesson":
        decision = dict(status="validated", lesson="Reusable lesson.", tags=["test"])
    others = {"stay": {"status": "hypothesis" if label == "lesson" else "queued"}}
    state = dict(version=1, **{collection: dict(chosen=decision, **others)})
    path.write_text(as_json(state))
    git(root, "add", filename)
    if name != "uncommitted-evidence":
        git(root, "add", REPORT)
    git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-m", "Freeze local fixture")
    if name == "edited-decision":
        state[collection]["chosen"]["suite"] = "changed"
        path.write_text(as_json(state))
    if label == "lesson":
        state[collection]["stay"]["lesson"] = "Uncommitted edit to preserve."
        path.write_text(as_json(state))
    selection = ["chosen", "stay"] if name == "mixed-selection" else ["chosen"]
    return path, filename, label, collection, selection


def evaluate(name, baseline):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        path, filename, label, collection, selection = fixture(root, name)
        before = load(path)
        target = dict(archived=(["chosen"] if name in PASS else []), retained=(["stay"] if name in PASS else ["chosen", "stay"]),
                      committed_recovery=name in PASS, accepted=name in PASS, preserved_other=True)
        if baseline:
            return dict(expected=target)
        receipt = None
        try:
            with patch("scripts.rsi.ROOT", new=root):
                receipt = rsi.archive(path, label, selection)
        except (ValueError, KeyError, subprocess.SubprocessError):
            pass
        after = load(path)
        recovered = False
        if receipt is not None:
            committed = json.loads(git(root, "show", f"{receipt['commit']}:{filename}"))
            recovered = committed[collection]["chosen"] == before[collection]["chosen"]
            assert receipt["path"] == filename
        observed = dict(archived=receipt["archived"] if receipt else [], retained=sorted(after[collection]),
                        committed_recovery=recovered, accepted=receipt is not None,
                        preserved_other=after[collection]["stay"] == before[collection]["stay"])
        return dict(expected=target, observed=observed)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git(ROOT, "rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git(ROOT, "show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["bounded-archive"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name, args.baseline_only) for name in names}
    passed = None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values())
    print(as_json(dict(version=1, suite="bounded-archive", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
