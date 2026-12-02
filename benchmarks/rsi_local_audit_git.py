"""Measure implicit Git object transfers in local evidence-audit fixtures."""

from hashlib import sha256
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
from engine.data import as_json
from scripts import rsi

SUITE = "offline-audit-git-object-access"
PROTOCOL = "rsi/local-audit-git-protocol-v1.json"
HARNESS = "benchmarks/rsi_local_audit_git.py"
PINNED = {
    "rsi/protocol-v1.json": as_json(dict(version=1, suites={"forecast": dict(scenarios=["once"], max_ratio=1)})),
    "benchmarks/rsi.py": "# Local forecast runner fixture\n",
}


def local_git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], timeout=10, stderr=subprocess.DEVNULL)


def working_file(root, path, contents):
    destination = root / path
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(contents, encoding="utf-8")


def fixture(root):
    root.mkdir()
    local_git(root, "init", "-q", "-b", "main")
    local_git(root, "config", "uploadpack.allowFilter", "true")
    local_git(root, "config", "uploadpack.allowAnySHA1InWant", "true")
    for path, content in PINNED.items():
        working_file(root, path, content)
    local_git(root, "add", *PINNED)
    local_git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
              "commit", "-m", "Record local forecast fixture")
    return local_git(root, "rev-parse", "HEAD").decode().strip()


def evidence(root, commit, many):
    document = dict(version=1, suite="forecast", protocol_anchor=commit,
                    protocol_digest=sha256("".join(PINNED.values()).encode()).hexdigest(),
                    candidate_base=commit, candidate_dirty=False, elapsed_ms=1, passed=True,
                    rows={"once": dict(candidate_error=1, baseline_error=2)})
    body = as_json(document)
    path = "rsi/evidence/fixture-forecast.json"
    working_file(root, path, body)
    decision = dict(status="accepted", suite="forecast", evidence=path,
                    evidence_sha256=sha256(body.encode()).hexdigest(), experiment_elapsed_ms=1)
    return dict(version=1, protocol_anchor=commit,
                hypotheses={f"fixture-{index}": decision for index in range(8 if many else 1)})


def observe(name, work, source, commit):
    if name == "complete":
        repo = source
    else:
        repo = work / name
        local_git(work, "clone", "--no-checkout", "--filter=blob:none", source.as_uri(), str(repo))
        for path, content in PINNED.items():
            working_file(repo, path, content)
        if name == "local-pins":
            for path in PINNED:
                local_git(repo, "show", f"HEAD:{path}")
            local_git(repo, "remote", "set-url", "origin", (work / "absent-origin").as_uri())
    state = evidence(repo, commit, many=name == "batch-missing")
    trace = work / f"{name}.trace"
    origin_check = (repo / ".git" / "objects" / "pack")
    packs = len(list(origin_check.glob("*.pack")))
    original = subprocess.check_output

    def old_git(*args, **kwargs):
        env = dict(kwargs.get("env", os.environ))
        env.pop("GIT_NO_LAZY_FETCH", None)
        return original(*args, **dict(kwargs, env=env))

    run_git = old_git if name == "legacy-no-lazy-variable" else original
    with patch.object(rsi, "ROOT", repo), patch.dict(os.environ, {"GIT_TRACE2_EVENT": str(trace)}), patch(
            "scripts.rsi.subprocess.check_output", new=run_git):
        report = rsi.audit(state, verify=name != "quick")
    events = [json.loads(line) for line in trace.read_text().splitlines()] if trace.is_file() else []
    children = [event for event in events if event.get("event") == "child_start"]
    transports = sum(item.get("child_class", "").startswith("transport/") for item in children)
    fetches = sum("fetch" in item.get("argv", []) for item in children)
    return dict(result=report, transports=transports, fetches=fetches,
                pack_growth=len(list(origin_check.glob("*.pack"))) - packs,
                git_started=any(item.get("event") == "start" for item in events))


def measure(contract):
    with TemporaryDirectory(prefix="frugal-local-audit-") as directory, patch.dict(os.environ, {
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_ALLOW_PROTOCOL": "file", "GIT_NO_LAZY_FETCH": "0", "GIT_TRACE2_EVENT": "0"}):
        work = Path(directory)
        source = work / "source"
        commit = fixture(source)
        return {name: observe(name, work, source, commit) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        old = baseline[name]
        if not old["result"]["pass_"] or row["result"]["checked"] != old["result"]["checked"]:
            return False
        if row["git_started"] != (name != "quick") or row["pack_growth"] != 0 or row["transports"] != 0:
            return False
        if name in contract["cold"]:
            expected = {f"fixture-{idx}": "frozen-check-failed" for idx in range(old["result"]["checked"])}
            if (row["result"]["pass_"] or row["result"]["issues"] != expected
                    or old["transports"] <= 0 or old["pack_growth"] <= 0):
                return False
        elif not (row == old and row["result"]["pass_"]):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
