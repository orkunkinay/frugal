"""Run new frozen experiments with local Git and untracked-file checks."""

import argparse
from functools import partial
import subprocess

from benchmarks import frozen
from engine.data import as_json
from engine.git_access import local_git_environment

INPUTS = (*frozen.INPUTS, "benchmarks/frozen_checked.py", "engine/git_access.py")


def read_git(root, *args, input=None):
    if args[0] == "status":
        args = tuple("--untracked-files=normal" if arg == "--untracked-files=no" else arg for arg in args)
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(root), *args],
                                   input=input, stderr=subprocess.DEVNULL, timeout=15,
                                   env=local_git_environment())


def collect(root, suite, protocol, runner, anchor, evaluate, compare, *, baseline=None, inputs=()):
    report = frozen.collect(root, suite, protocol, runner, anchor, evaluate, compare,
                            baseline=baseline, inputs=(*INPUTS, *inputs), read_git=partial(read_git, root))
    return dict(report, worktree_check="tracked-and-untracked")


def run(root, suite, protocol, runner, evaluate, compare, *, description=None, inputs=(), argv=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--anchor", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--baseline-only", action="store_true", help="record unpaired baseline rows")
    mode.add_argument("--baseline", help="Git revision containing the frozen baseline report")
    args = parser.parse_args(argv)
    try:
        result = collect(root, suite, protocol, runner, args.anchor, evaluate, compare,
                         baseline=args.baseline, inputs=inputs)
    except (subprocess.SubprocessError, OSError):
        parser.error("local frozen inputs or checkout are unavailable")
    except ValueError as error:
        parser.error(str(error))
    print(as_json(result))
