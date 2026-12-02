"""Run a paired benchmark against an explicit, immutable Git baseline."""

import argparse
from functools import partial
import hashlib
import subprocess
from time import perf_counter

from engine.data import as_json, commit_hash, decode_json, versioned
from engine.git_evidence import frozen_blobs


INPUTS = ("benchmarks/frozen.py", "engine/git_evidence.py")


def git(root, *args, input=None):
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(root), *args], input=input,
                                   stderr=subprocess.DEVNULL, timeout=15)


def checkout_state(read):
    entries = read("status", "--porcelain=v2", "--branch", "--no-ahead-behind", "--untracked-files=no").splitlines()
    prefix = b"# branch.oid "
    revisions = [item[len(prefix):] for item in entries if item.startswith(prefix)]
    if len(revisions) != 1:
        raise ValueError("checkout revision is unavailable")
    return commit_hash(revisions[0].decode("ascii")), any(not item.startswith(b"# ") for item in entries)


def collect(root, suite, protocol, runner, anchor, evaluate, compare, *, baseline=None, inputs=(), read_git=None):
    """Collect one paired report or an unpaired baseline from a pinned protocol."""
    read = read_git if read_git is not None else partial(git, root)
    start, dirty = checkout_state(read)
    refs = (anchor,) if baseline is None else (anchor, baseline)
    revisions = read("rev-parse", "--revs-only", "--end-of-options",
                     *(f"{ref}^{{commit}}" for ref in refs)).decode("ascii").splitlines()
    if len(revisions) != len(refs):
        raise ValueError("expected a protocol anchor and valid baseline revision")
    anchor, *paired = map(commit_hash, revisions)
    paths = (protocol, runner, *inputs)
    requests = [f"{anchor}:{path}" for path in paths]
    if paired:
        requests.append(f"{paired[0]}:rsi/evidence/{suite}-baseline.json")
    frozen = frozen_blobs(requests, read)
    for path, pinned in zip(paths, frozen[:len(paths)], strict=True):
        if (root / path).read_bytes() != pinned:
            raise ValueError(f"{path} differs from the frozen experiment")
    contract = versioned(decode_json(frozen[0]))["suites"][suite]
    expected = set(contract["scenarios"])
    previous = versioned(decode_json(frozen[-1]))["rows"] if paired else None
    if previous is not None and set(previous) != expected:
        raise ValueError("baseline scenarios differ from the frozen experiment")

    started = perf_counter()
    rows = evaluate(contract)
    if not isinstance(rows, dict) or set(rows) != expected:
        raise ValueError("evaluated scenarios differ from the frozen experiment")
    passed = compare(rows, previous, contract) if paired else None
    if paired and type(passed) is not bool:
        raise ValueError("paired comparison needs an explicit verdict")
    elapsed_ms = round((perf_counter() - started) * 1000)
    end, dirty_end = checkout_state(read)
    result = dict(version=1, suite=suite, protocol_anchor=anchor,
                  protocol_digest=hashlib.sha256(frozen[0] + frozen[1]).hexdigest(),
                  candidate_base=start, candidate_dirty=dirty or dirty_end or start != end,
                  elapsed_ms=elapsed_ms, rows=rows, passed=passed)
    if paired:
        result["baseline_commit"] = paired[0]
    return result


def run(root, suite, protocol, runner, evaluate, compare, *, description=None, inputs=(), argv=None):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--anchor", required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--baseline-only", action="store_true", help="record unpaired baseline rows")
    mode.add_argument("--baseline", help="Git revision containing the frozen baseline report")
    args = parser.parse_args(argv)
    try:
        result = collect(root, suite, protocol, runner, args.anchor, evaluate, compare,
                         baseline=args.baseline, inputs=(*INPUTS, *inputs))
    except (subprocess.SubprocessError, OSError):
        parser.error("frozen inputs or checkout are unavailable")
    except ValueError as error:
        parser.error(str(error))
    print(as_json(result))
