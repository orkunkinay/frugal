"""Keep Git history while testing an on-demand checkout of the current files."""

from os import environ
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_ci_checkout_depth import FETCH_DEPTH, WORKFLOW, WORKFLOW_RUN, fixture, git, signature, verify

SUITE = "ci-full-history-partial-checkout"
PROTOCOL = "rsi/ci-partial-checkout-protocol-v1.json"
HARNESS = "benchmarks/rsi_ci_partial_checkout.py"
INPUTS = ("benchmarks/rsi_ci_checkout_depth.py",)
FILTER = re.compile(r"(?m)^          filter: blob:none\n")


def checkout(source, target, ref, partial):
    target.mkdir()
    git(target, "init", "--quiet")
    git(target, "remote", "add", "origin", source.as_uri())
    git(target, "config", "fetch.unpackLimit", "1")
    refspecs = ["+refs/heads/*:refs/remotes/origin/*", "+refs/tags/*:refs/tags/*"]
    target_ref = "refs/remotes/origin/push"
    if ref.startswith("refs/pull/"):
        target_ref = ref.replace("refs/pull/", "refs/remotes/pull/", 1)
        refspecs.append(f"+{ref}:{target_ref}")
    filters = ("--filter=blob:none",) if partial else ()
    git(target, "-c", "protocol.file.allow=always", "fetch", "--no-tags", *filters, "origin", *refspecs)
    git(target, "-c", "protocol.file.allow=always", "checkout", "--quiet", "--detach", target_ref)


def pack_bytes(target):
    return sum(item.stat().st_size for item in (target / ".git/objects/pack").glob("*.pack"))


def measure(contract):
    job = (ROOT / WORKFLOW).read_text()
    depth, commands = FETCH_DEPTH.search(job), WORKFLOW_RUN.findall(job)
    if not depth or depth[1] != "0" or commands != contract["commands"]:
        raise ValueError("workflow does not hold history and validation checks fixed")
    partial = FILTER.search(job) is not None
    rows = {"workflow": dict(partial=partial, invariant=signature(FILTER.sub("", job)))}
    with TemporaryDirectory() as folder:
        root = Path(folder).resolve()
        origin = root / "origin.git"
        entrypoints = fixture(origin, contract["source_commit"])
        git(origin, "config", "uploadpack.allowFilter", "true")
        git(origin, "config", "uploadpack.allowReachableSHA1InWant", "true")
        for name, (ref, tip) in entrypoints.items():
            target = root / name
            checkout(origin, target, ref, partial)
            received = pack_bytes(target)
            # Checkout may fetch current file contents. Verification runs offline.
            with patch.dict(environ, {"GIT_ALLOW_PROTOCOL": "", "GIT_NO_LAZY_FETCH": "1"}):
                history = git(target, "rev-list", "--count", "HEAD")
                missing = git(target, "rev-list", "--objects", "--all", "--missing=print")
                checks = verify(target, commands)
            rows[name] = dict(received=received, transferred_during_checks=pack_bytes(target) - received,
                              complete_history=git(target, "rev-parse", "--is-shallow-repository") == "false",
                              correct_tip=git(target, "rev-parse", "HEAD") == tip,
                              commits=int(history), objects_missing=sum(line.startswith("?") for line in missing.splitlines()),
                              checks=checks)
    return rows


def compare(rows, baseline, contract):
    old, new = baseline["workflow"], rows["workflow"]
    return (not old["partial"] and new["partial"] and old["invariant"] == new["invariant"]
            and all(rows[name]["checks"] == baseline[name]["checks"]
                    and rows[name]["checks"]["unit_passed"] == contract["unit_tests"]
                    and rows[name]["checks"]["budget_passed"] and rows[name]["commits"] > 100
                    and rows[name]["commits"] == baseline[name]["commits"]
                    and rows[name]["correct_tip"] and baseline[name]["correct_tip"]
                    and rows[name]["complete_history"] and baseline[name]["complete_history"]
                    and rows[name]["objects_missing"] > 0 and baseline[name]["objects_missing"] == 0
                    and rows[name]["transferred_during_checks"] == baseline[name]["transferred_during_checks"] == 0
                    and rows[name]["received"] * 100 <= baseline[name]["received"] * contract["max_pack_percent"]
                    for name in ("push", "merge")))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
