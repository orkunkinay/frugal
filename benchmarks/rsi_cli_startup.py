"""Measure project modules loaded by isolated CLI invocations."""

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

PROTOCOL = "rsi/cli-cold-start-protocol-v1.json"
HARNESS = "benchmarks/rsi_cli_startup.py"
WRAPPER = """
from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
import runpy
import sys

sys.argv = sys.argv[1:]
stdout, stderr = StringIO(), StringIO()
code = 0
with redirect_stdout(stdout), redirect_stderr(stderr):
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as error:
        code = error.code
modules = sorted(name for name in sys.modules if name.startswith(("engine.", "runtime.")))
print(json.dumps(dict(code=code, stdout=stdout.getvalue(), stderr=stderr.getvalue(), modules=modules)))
"""


def commands(name, temp):
    date = ["--as-of", "2026-11-30"]
    return {
        "help": ["--help"],
        "brief-scan": ["scan", "benchmarks/fixtures/node", "--brief", "3"],
        "failed-scan": ["scan", str(temp / "absent")],
        "estimate": ["estimate", "examples/workload.json", *date],
        "forecast": ["forecast", "examples/series.json", *date],
        "check": ["check", "examples/frugal.json", "examples/workload.json", "--kind", "projected", *date],
        "frontier": ["frontier", "examples/frontier.json"],
        "guard": ["generate-guard", "examples/guard.json", str(temp / "guard.py")],
    }[name]


def evaluate(name):
    samples = []
    with TemporaryDirectory() as directory:
        temp = Path(directory)
        path = temp / "guard.py"
        argv = [sys.executable, "-I", "-c", WRAPPER, "scripts/frugal.py", *commands(name, temp)]
        for _ in range(3):
            started = perf_counter_ns()
            result = json.loads(subprocess.check_output(argv, cwd=ROOT, timeout=8))
            samples.append(round((perf_counter_ns() - started) / 1000, 1))
            artifact = hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
            path.unlink(missing_ok=True)
    modules = result.pop("modules")
    return dict(modules=modules, code=result["code"], artifact_sha256=artifact,
                output_sha256=hashlib.sha256(as_json(result).encode()).hexdigest(), samples_us=samples,
                median_us=median(samples))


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
    names = load(ROOT / PROTOCOL)["suites"]["lean-cli-startup"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name) for name in names}
    passed = None
    if args.baseline_only:
        assert rows["failed-scan"]["code"] == 2
        assert all(row["code"] == 0 for name, row in rows.items() if name != "failed-scan")
    else:
        baseline = load(ROOT / "rsi/evidence/lean-cli-startup-baseline.json")["rows"]
        passed = all(set(row["modules"]) < set(baseline[name]["modules"])
                     and all(row[field] == baseline[name][field] for field in ("code", "artifact_sha256", "output_sha256"))
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite="lean-cli-startup", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
