"""Compare Git transport and diff results in complete and partial repositories."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_local_audit_git import local_git, working_file
from engine.discovery import changed_paths, scan

SUITE = "offline-discovery-git-diff"
PROTOCOL = "rsi/local-diff-git-protocol-v1.json"
HARNESS = "benchmarks/rsi_local_diff_git.py"
FIXTURE_HELPER = "benchmarks/rsi_local_audit_git.py"


def fixture(root):
    root.mkdir()
    local_git(root, "init", "-q", "-b", "main")
    local_git(root, "config", "uploadpack.allowFilter", "true")
    local_git(root, "config", "uploadpack.allowAnySHA1InWant", "true")
    working_file(root, "app/route.py", "requests.get(address)\n")
    working_file(root, "README.md", "Original fixture.\n")
    working_file(root, ".gitignore", "app/ignored.py\n")
    local_git(root, "add", ".")
    author = ("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid")
    local_git(root, *author, "commit", "-m", "Record baseline source")
    base = local_git(root, "rev-parse", "HEAD").decode().strip()
    working_file(root, "app/route.py", "requests.post(address)\n")
    working_file(root, "README.md", "New fixture.\n")
    local_git(root, "add", ".")
    local_git(root, *author, "commit", "-m", "Update fixture source")
    return base


def observe(name, work, source, ref):
    filter_type = ("blob:none" if name == "blob-filter" else None if name in {"complete", "nested", "unknown-ref"}
                   else "tree:0")
    repo = work / name
    args = ["clone", "--no-checkout"]
    if filter_type is not None:
        args.append(f"--filter={filter_type}")
    local_git(work, *args, source.as_uri(), str(repo))
    local_git(repo, "checkout", "-q", "main")
    if name == "hydrated":
        local_git(repo, "diff", "--name-only", "--no-renames", ref)
        local_git(repo, "remote", "set-url", "origin", (work / "absent-origin").as_uri())
    working_file(repo, "app/new.py", "variable = 1\n")
    working_file(repo, "app/ignored.py", "ignored = 1\n")
    packs = repo / ".git" / "objects" / "pack"
    before = len(list(packs.glob("*.pack")))
    trace = work / f"{name}.trace"
    original = subprocess.run

    def old_git(*args, **kwargs):
        env = dict(kwargs.get("env", os.environ))
        env.pop("GIT_NO_LAZY_FETCH", None)
        return original(*args, **dict(kwargs, env=env))

    errors, result = None, None
    run_git = old_git if name == "legacy-no-lazy-variable" else original
    root = repo / "app" if name == "nested" else repo
    base = "0" * 40 if name == "unknown-ref" else ref
    with patch.dict(os.environ, {"GIT_TRACE2_EVENT": str(trace)}), patch("engine.discovery.subprocess.run", new=run_git):
        try:
            if name == "broad":
                discovery = scan(root)
                result = [discovery["changed_paths"], discovery["files_scanned"]]
            else:
                result = sorted(changed_paths(root, base))
        except ValueError as error:
            errors = str(error)
    events = [json.loads(line) for line in trace.read_text().splitlines()] if trace.is_file() else []
    transport = sum(event.get("event") == "child_start" and event.get("child_class", "").startswith("transport/")
                    for event in events)
    return dict(changes=result, error=errors, transports=transport,
                pack_growth=len(list(packs.glob("*.pack"))) - before,
                git_started=any(event.get("event") == "start" for event in events))


def measure(contract):
    with TemporaryDirectory(prefix="frugal-local-diff-") as directory, patch.dict(os.environ, {
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "file", "GIT_NO_LAZY_FETCH": "0", "GIT_TRACE2_EVENT": "0"}):
        work = Path(directory)
        source = work / "source"
        base = fixture(source)
        return {name: observe(name, work, source, base) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        old = baseline[name]
        if row["transports"] != 0 or row["pack_growth"] != 0:
            return False
        if name in contract["cold"]:
            if not (row["git_started"] and row["changes"] is None and row["error"] == contract["local_error"]
                    and old["changes"] == contract["complete_changes"] and old["error"] is None
                    and old["transports"] > 0 and old["pack_growth"] > 0):
                return False
        elif row != old or row["changes"] != contract["preserved"].get(name):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(FIXTURE_HELPER,))
