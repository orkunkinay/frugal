"""Compare working-tree receipts and local Git access on frozen benchmark inputs."""

import json
import os
from pathlib import Path
from subprocess import SubprocessError
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks import frozen
from engine.data import as_json

SUITE = "checked-frozen-worktrees"
PROTOCOL = "rsi/checked-worktree-protocol-v1.json"
HARNESS = "benchmarks/rsi_checked_worktree.py"
SYNTHETIC = "sample"
EXTRAS = (*frozen.INPUTS, "benchmarks/frozen_checked.py", "engine/git_access.py")
PINS = {"protocol.json": as_json(dict(version=1, suites={SYNTHETIC: dict(scenarios=["one"])})),
        "runner.py": "# Frozen fixture\n", **{name: "# Local fixture\n" for name in EXTRAS}}


def put(root, path, content):
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content)


def fixture(root):
    root.mkdir(parents=True)
    frozen.git(root, "init", "-q", "-b", "main")
    frozen.git(root, "config", "uploadpack.allowFilter", "true")
    files = dict(PINS, **{".gitignore": "scratch/\n", "tracked.txt": "original\n"})
    files[f"rsi/evidence/{SYNTHETIC}-baseline.json"] = as_json(dict(version=1, rows={"one": 10}))
    for path, text in files.items():
        put(root, path, text)
    frozen.git(root, "add", ".")
    commit(root)
    return frozen.git(root, "rev-parse", "HEAD").decode().strip()


def commit(root):
    frozen.git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
               "-c", "commit.gpgsign=false", "commit", "--allow-empty", "-qm", "Record fixture")


def observe(name, directory, candidate):
    repo = directory / "source"
    anchor = fixture(repo)
    if name == "missing-object":
        clone = directory / "partial"
        frozen.git(repo, "clone", "--filter=blob:none", "--no-checkout", repo.as_uri(), str(clone))
        for path, text in PINS.items():
            put(clone, path, text)
        repo = clone
    if name == "untracked":
        put(repo, "local/inputs.txt", "7")
    if name == "ignored":
        put(repo, "scratch/ignored.tmp", "byproduct")
    if name == "staged":
        put(repo, "tracked.txt", "modified")
        frozen.git(repo, "add", "tracked.txt")
    if name == "pin-changed":
        put(repo, "runner.py", "# Changed\n")

    def evaluate(_):
        if name == "added-during-run":
            put(repo, "local/artifact", "new local file")
        if name == "head-changed":
            commit(repo)
        reads = 7 if name == "untracked" and (repo / "local/inputs.txt").is_file() else 2
        return {"one": reads}

    def compare(rows, previous, _):
        return rows["one"] < previous["one"]

    trace = directory / "git.trace"
    before_packs = len(list((repo / ".git" / "objects" / "pack").glob("*.pack")))
    output = dict(error=None, dirty=None, worktree=None, rows=None)
    with patch.dict(os.environ, {"GIT_TRACE2_EVENT": str(trace)}):
        try:
            runner = frozen.collect if candidate is None else candidate
            kwargs = dict(baseline=anchor, inputs=EXTRAS) if candidate is None else dict(baseline=anchor)
            report = runner(repo, SYNTHETIC, "protocol.json", "runner.py", anchor, evaluate, compare, **kwargs)
            output.update(dirty=report["candidate_dirty"], worktree=report.get("worktree_check"), rows=report["rows"])
        except (OSError, ValueError, SubprocessError):
            output["error"] = "pinned input unavailable or changed"
    events = [json.loads(line) for line in trace.read_text().splitlines()]
    transports = sum(event.get("event") == "child_start" and event.get("child_class", "").startswith("transport/")
                     for event in events)
    output.update(transports=transports,
                  new_packs=len(list((repo / ".git" / "objects" / "pack").glob("*.pack"))) - before_packs)
    return output


def receipt_controls():
    from engine import rsi_verification

    check = getattr(rsi_verification, "verify_worktree_check", None)
    if check is None:
        return None
    cases = [
        ({}, ()),
        ({"worktree_check": "tracked-and-untracked"}, EXTRAS),
        ({}, EXTRAS),
        ({"worktree_check": "tracked-only"}, EXTRAS),
    ]
    statuses = []
    for report, paths in cases:
        try:
            check(report, paths)
            statuses.append("valid")
        except ValueError:
            statuses.append("invalid")
    return statuses


def measure(contract):
    try:
        from benchmarks.frozen_checked import collect
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.frozen_checked":
            raise
        collect = None
    with TemporaryDirectory(prefix="frugal-frozen-checkout-") as directory, patch.dict(os.environ, {
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "file", "GIT_NO_LAZY_FETCH": "0"}):
        root = Path(directory)
        rows = {name: observe(name, root / name, collect) for name in contract["scenarios"] if name != "receipts"}
        rows["receipts"] = receipt_controls()
        return rows


def compare(rows, baseline, contract):
    for key, (old_dirty, new_dirty) in contract["worktrees"].items():
        before, after = baseline[key], rows[key]
        if (before["dirty"] is not old_dirty or after["dirty"] is not new_dirty
                or before["error"] is not None or after["error"] is not None
                or before["rows"] != after["rows"] or before["worktree"] is not None
                or after["worktree"] != "tracked-and-untracked"
                or before["transports"] != 0 or after["transports"] != 0):
            return False
    absent, old_absent = rows["missing-object"], baseline["missing-object"]
    return (rows["pin-changed"] == baseline["pin-changed"] and rows["pin-changed"]["error"] is not None
            and old_absent["error"] is None and old_absent["transports"] >= 1 and old_absent["new_packs"] >= 1
            and absent["error"] is not None and absent["transports"] == absent["new_packs"] == 0
            and old_absent["rows"] == {"one": 2} and baseline["receipts"] is None
            and rows["receipts"] == contract["receipts"])


if __name__ == "__main__":
    frozen.run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
