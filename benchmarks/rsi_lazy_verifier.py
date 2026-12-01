"""Measure a smaller routine RSI entry point without altering acceptance checks."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load

PROTOCOL = "rsi/lazy-verifier-protocol-v1.json"
HARNESS = "benchmarks/rsi_lazy_verifier.py"
WRAPPER = """
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import runpy
import sys

sys.argv = sys.argv[1:]
output, error = StringIO(), StringIO()
status = 0
with redirect_stdout(output), redirect_stderr(error):
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as exc:
        status = exc.code
print(json.dumps(dict(code=status, stdout=output.getvalue(), stderr=error.getvalue(),
                      verifier="engine.rsi_verification" in sys.modules)))
"""


def evaluate(name, state_path):
    commands = {
        "help": ["--help"], "summary": ["summary"], "plan": ["plan"], "quick-audit": ["audit"],
        "deep-audit": ["audit", "--verify"],
    }
    samples = []
    for _ in range(5):
        before = perf_counter_ns()
        data = json.loads(subprocess.check_output(
            [sys.executable, "-I", "-c", WRAPPER, "scripts/rsi.py", "--state", str(state_path), *commands[name]],
            timeout=15, cwd=ROOT))
        samples.append(round((perf_counter_ns() - before) / 1000, 1))
    verifier = data.pop("verifier")
    return dict(output_sha256=hashlib.sha256(as_json(data).encode()).hexdigest(), code=data["code"],
                verifier_loaded=verifier, main_bytes=(ROOT / "scripts/rsi.py").stat().st_size,
                samples_us=samples, median_us=median(samples))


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
    contract = load(ROOT / PROTOCOL)
    state = json.loads(git("show", f"{contract['history']}:rsi/state.json"))
    names = contract["suites"]["lazy-rsi-verification"]["scenarios"]
    state["hypotheses"] = {key: state["hypotheses"][key] for key in
                           ("focus-scan", "responsive-forecast", "defer-rsi-verifier-load")}
    started = perf_counter()
    with TemporaryDirectory() as directory:
        path = Path(directory) / "state.json"
        path.write_text(as_json(state))
        rows = {name: evaluate(name, path) for name in names}
    passed = None
    if not args.baseline_only:
        previous = load(ROOT / "rsi/evidence/lazy-rsi-verification-baseline.json")["rows"]
        passed = all(row["output_sha256"] == previous[name]["output_sha256"] and row["code"] == 0
                     and row["main_bytes"] * 2 <= previous[name]["main_bytes"]
                     and row["verifier_loaded"] == (name == "deep-audit")
                     for name, row in rows.items())
    else:
        assert all(row["code"] == 0 for row in rows.values())
    print(as_json(dict(version=1, suite="lazy-rsi-verification", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
