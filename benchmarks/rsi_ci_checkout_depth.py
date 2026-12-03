"""Compare identical CI checks after full and tip-only local Git fetches."""

from hashlib import sha256
from functools import partial
import json
from os import environ
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "ci-tip-checkout-depth"
PROTOCOL = "rsi/ci-checkout-depth-protocol-v1.json"
HARNESS = "benchmarks/rsi_ci_checkout_depth.py"
WORKFLOW = ".github/workflows/test.yml"
FETCH_DEPTH = re.compile(r"(?m)^          fetch-depth: (0|1)$")
WORKFLOW_RUN = re.compile(r"(?m)^      - run: (.+)$")
TEST_COUNT = re.compile(r"(?m)^Ran (\d+) tests? in ")


def execute(root, command, *, input=None, env=None, check=True):
    return subprocess.run(command, cwd=root, capture_output=True, text=True, check=check,
                          timeout=20, input=input, env=env)


def git(root, *args, **settings):
    return execute(root, ["git", "--no-replace-objects", *args], **settings).stdout.strip()


def fixture(source, pin):
    source.mkdir()
    git(source, "init", "--bare", "--quiet")
    objects = Path(git(ROOT, "rev-parse", "--path-format=absolute", "--git-path", "objects"))
    (source / "objects/info/alternates").write_text(str(objects) + "\n")
    git(source, "update-ref", "refs/heads/push", pin)
    author = dict(environ, GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                  GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
                  GIT_AUTHOR_DATE="2026-12-03T00:00:00Z", GIT_COMMITTER_DATE="2026-12-03T00:00:00Z")
    tree = git(source, "rev-parse", f"{pin}^{{tree}}")
    prior = git(source, "rev-parse", f"{pin}^")
    branch = git(source, "commit-tree", tree, "-p", prior, env=author, input="Fixture branch\n")
    merge = git(source, "commit-tree", tree, "-p", pin, "-p", branch, env=author, input="Fixture merge\n")
    git(source, "update-ref", "refs/pull/1/merge", merge)
    return {"push": ("refs/heads/push", pin), "merge": ("refs/pull/1/merge", merge)}


def checkout(origin, target, ref, depth):
    target.mkdir()
    git(target, "init", "--quiet")
    limits = () if depth == 0 else ("--depth=1",)
    git(target, "-c", "protocol.file.allow=always", "-c", "fetch.unpackLimit=1",
        "fetch", "--no-tags", *limits, origin.as_uri(), ref)
    git(target, "checkout", "--quiet", "--detach", "FETCH_HEAD")
    packs = list((target / ".git/objects/pack").glob("*.pack"))
    if len(packs) != 1:
        raise ValueError("local fetch must retain one received pack")
    return packs[0].stat().st_size


def signature(value):
    return sha256(as_json(value).encode()).hexdigest()


def verify(root, commands):
    tests, replay, budget = map(shlex.split, commands)
    unit = execute(root, tests, check=False)
    benchmark = execute(root, replay)
    policy = execute(root, budget)
    matched = TEST_COUNT.search(unit.stderr)
    passed_tests = sorted(line for line in unit.stderr.splitlines() if line.endswith(" ... ok"))
    failed = sorted(line.split(" ", 1)[0] for line in unit.stderr.splitlines()
                    if line.endswith((" ... ERROR", " ... FAIL")))
    if not matched or int(matched[1]) != len(passed_tests) + len(failed):
        raise ValueError("workflow unit results could not be classified")
    results = json.loads(benchmark.stdout)
    del results["detection"]["median_scan_us"]
    del results["runtime"]["median_batch_us"]
    check = json.loads(policy.stdout)
    return dict(tests=int(matched[1]), unit_passed=len(passed_tests), unit_exit=unit.returncode,
                failed_cases=failed, cases=signature(passed_tests), benchmark=signature(results),
                budget=signature(check), budget_passed=check["pass"])


def measure(contract, depth):
    workflow = (ROOT / WORKFLOW).read_text()
    declared = FETCH_DEPTH.search(workflow)
    commands = WORKFLOW_RUN.findall(workflow)
    if not declared or commands != contract["commands"]:
        raise ValueError("CI workflow differs from the verified commands")
    rows = {"workflow": dict(tried_depth=depth, declared_depth=int(declared[1]),
                             unchanged=signature(FETCH_DEPTH.sub("", workflow)))}
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        origin = root / "fixture.git"
        for name, (ref, tip) in fixture(origin, contract["source_commit"]).items():
            target = root / name
            pack = checkout(origin, target, ref, depth)
            raw = git(target, "cat-file", "-p", "HEAD")
            parents = sum(line.startswith("parent ") for line in raw.partition("\n\n")[0].splitlines())
            rows[name] = dict(pack_bytes=pack, commits=int(git(target, "rev-list", "--count", "HEAD")),
                              shallow=git(target, "rev-parse", "--is-shallow-repository") == "true",
                              correct_tip=git(target, "rev-parse", "HEAD") == tip,
                              parents=parents, checks=verify(target, commands))
    return rows


def compare(rows, baseline, contract):
    before, after = baseline["workflow"], rows["workflow"]
    return (before["tried_depth"] == 0 and after["tried_depth"] == 1 and before["unchanged"] == after["unchanged"]
            and all(rows[key]["checks"] == baseline[key]["checks"]
                    and rows[key]["checks"]["tests"] == contract["unit_tests"]
                    and rows[key]["checks"]["unit_exit"] == 0
                    and rows[key]["checks"]["budget_passed"]
                    and rows[key]["correct_tip"] and baseline[key]["correct_tip"]
                    and rows[key]["parents"] == baseline[key]["parents"] == parents
                    and rows[key]["shallow"] and not baseline[key]["shallow"]
                    and rows[key]["commits"] == 1 and baseline[key]["commits"] > 100
                    and rows[key]["pack_bytes"] * 2 < baseline[key]["pack_bytes"]
                    for key, parents in (("push", 1), ("merge", 2))))


if __name__ == "__main__":
    trial = 0 if "--baseline-only" in sys.argv else 1
    run(ROOT, SUITE, PROTOCOL, HARNESS, partial(measure, depth=trial), compare, description=__doc__)
