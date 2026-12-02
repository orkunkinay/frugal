"""Compare common benchmark setup with a shared pinned runner on real Git fixtures."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load

SUITE = "shared-frozen-benchmark-runner"
PROTOCOL = "rsi/frozen-runner-protocol-v1.json"
HARNESS = "benchmarks/rsi_frozen_runner.py"
PATHS = ("protocol.json", "runner.py", "fixture.txt")
SAMPLE = "sample-run"
SAMPLE_BASELINE = f"rsi/evidence/{SAMPLE}-baseline.json"


def git(root, *args, input=None):
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(root), *args],
                                   input=input, stderr=subprocess.DEVNULL, timeout=15)


def standalone(root, anchor, baseline, evaluate, check, read):
    revision = read("rev-parse", "--verify", "--end-of-options", f"{anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for index, path in enumerate(PATHS):
        pinned = read("show", f"{revision}:{path}")
        if pinned != (root / path).read_bytes():
            raise ValueError("different frozen input")
        if index < 2:
            digest.update(pinned)
    contract = load(root / PATHS[0])["suites"][SAMPLE]
    rows = evaluate(contract)
    passed = None if baseline is None else check(rows, load(root / SAMPLE_BASELINE)["rows"], contract)
    return dict(version=1, suite=SAMPLE, protocol_anchor=revision, protocol_digest=digest.hexdigest(),
                candidate_base=read("rev-parse", "HEAD").decode().strip(),
                candidate_dirty=bool(read("status", "--porcelain", "--untracked-files=no")), rows=rows, passed=passed)


def measure(name, candidate):
    with TemporaryDirectory() as scratch:
        root = Path(scratch)
        git(root, "init", "--quiet")

        def commit(*flags):
            git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.test",
                "-c", "commit.gpgsign=false", "commit", "--quiet", *flags, "-m", "Save fixture")
            return git(root, "rev-parse", "HEAD").decode().strip()

        files = {PATHS[0]: as_json(dict(version=1, suites={SAMPLE: {"scenarios": ["one"]}})),
                 PATHS[1]: "# Synthetic benchmark\n", PATHS[2]: "fixture\n", "input.txt": "original\n"}
        for path, data in files.items():
            (root / path).write_text(data)
        git(root, "add", ".")
        anchor = commit()
        baseline_file = root / SAMPLE_BASELINE
        baseline_file.parent.mkdir(parents=True)
        baseline_file.write_text(as_json(dict(version=1, rows={"one": {"calls": 3}})))
        git(root, "add", ".")
        original = commit()
        baseline = original
        if name == "untracked":
            (root / "local-result.json").write_text("{}")
        if name == "restored":
            (root / "input.txt").write_text("modified")
        if name in {"protocol-changed", "input-changed", "baseline-edited"}:
            path = {"protocol-changed": PATHS[0], "input-changed": PATHS[2], "baseline-edited": SAMPLE_BASELINE}[name]
            (root / path).write_text(as_json(dict(version=1, rows={"one": {"calls": 1}})))
        if name == "baseline":
            baseline = None
        if name == "baseline-missing":
            baseline = anchor

        calls = 0
        executed = False

        def read(*args, input=None):
            nonlocal calls
            calls += 1
            return git(root, *args, input=input)

        def evaluate(contract):
            nonlocal executed
            executed = True
            if name == "restored":
                (root / "input.txt").write_text(files["input.txt"])
            if name == "advanced":
                commit("--allow-empty")
            return {key: dict(calls=4 if name == "rejected" else 2) for key in contract["scenarios"]}

        def compare(rows, before, _contract):
            return rows["one"]["calls"] < before["one"]["calls"]

        try:
            if candidate is None:
                result = standalone(root, anchor, baseline, evaluate, compare, read)
            else:
                result = candidate(root, SAMPLE, PATHS[0], PATHS[1], anchor, evaluate, compare,
                                   baseline=baseline, inputs=PATHS[2:], read_git=read)
        except ValueError as problem:
            message = str(problem)
            error = ("different frozen input" if "differs" in message else
                     "missing frozen input" if "unavailable" in message else message)
            return dict(git_calls=calls, observed=dict(error=error, executed=executed))
        observed = dict(passed=result["passed"], dirty=result["candidate_dirty"],
                        original_revision=result["candidate_base"] == original, executed=executed)
        body = {key: result[key] for key in ("version", "suite", "protocol_digest", "rows", "passed")}
        return dict(git_calls=calls, observed=observed, body=hashlib.sha256(as_json(body).encode()).hexdigest())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git(ROOT, "rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git(ROOT, "show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    candidate = None
    if not args.baseline_only:
        from benchmarks.frozen import collect

        candidate = collect
    started = perf_counter()
    rows = {name: measure(name, candidate) for name in contract["scenarios"]}
    passed = None
    if candidate is not None:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["observed"] == contract["expected"][key]
                     and row["git_calls"] <= contract["max_git_calls"]
                     and (key not in contract["parity"] or row["body"] == baseline[key]["body"])
                     for key, row in rows.items()) and rows["clean"]["git_calls"] < baseline["clean"]["git_calls"]
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
