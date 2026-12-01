"""Measure dependencies of routine RSI commands and isolate missing SQLite."""

import argparse
from copy import deepcopy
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

SUITE = "lazy-rsi-write-backends"
PROTOCOL = "rsi/write-imports-protocol-v1.json"
HARNESS = "benchmarks/rsi_write_imports.py"
WRAPPER = """
import builtins
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
import json
import runpy
import sys

block = sys.argv[1] == "blocked"
sys.argv = sys.argv[2:]
base = builtins.__import__

def tracked(name, *args, **kwargs):
    if block and name in {"sqlite3", "_sqlite3"}:
        raise ModuleNotFoundError("controlled missing module", name=name)
    return base(name, *args, **kwargs)

builtins.__import__ = tracked
stdout, stderr = StringIO(), StringIO()
code, escaped = 0, False
with redirect_stdout(stdout), redirect_stderr(stderr):
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
    except SystemExit as error:
        code = error.code
    except ModuleNotFoundError as error:
        if not block or error.name not in {"sqlite3", "_sqlite3"}:
            raise
        code, escaped = 2, True
print(json.dumps(dict(code=code, escaped=escaped, stdout=stdout.getvalue(),
                      stderr=stderr.getvalue(), modules=[name for name in ("sqlite3", "tempfile")
                                                        if name in sys.modules])))
"""


def evaluate(name, history):
    readings = []
    rows = []
    for _ in range(5 if name == "summary" else 1):
        state = deepcopy(history)
        key = "cache-capacity-replay"
        if "record" in name:
            state["hypotheses"][key]["status"] = "queued"
        with TemporaryDirectory() as location:
            folder = Path(location)
            checkpoint = folder / "state.json"
            checkpoint.write_text(as_json(state))
            if name == "unavailable-lock":
                (folder / ".state.json.lock").mkdir()
            evidence = state["hypotheses"][key]["evidence"]
            commands = {
                "help": ["--help"], "summary": ["summary"], "plan": ["plan"], "audit": ["audit"],
                "deep-audit": ["audit", "--verify"], "blocked-summary": ["summary"], "blocked-plan": ["plan"],
                "record": ["record", key, evidence], "blocked-record": ["record", key, evidence],
                "unavailable-lock": ["record", key, evidence],
            }
            invocation = [sys.executable, "-I", "-c", WRAPPER, "blocked" if name.startswith("blocked") else "normal",
                          "scripts/rsi.py", "--state", str(checkpoint), *commands[name]]
            started = perf_counter_ns()
            result = json.loads(subprocess.check_output(invocation, cwd=ROOT, timeout=15))
            readings.append(round((perf_counter_ns() - started) / 1000, 1))
            modules = result.pop("modules")
            rows.append(dict(result, modules=modules, saved=load(checkpoint) != state))
    row = rows[-1]
    output = dict(stdout=row.pop("stdout"), stderr=row.pop("stderr"))
    return dict(row, digest=hashlib.sha256(as_json(output).encode()).hexdigest(), median_us=median(readings),
                samples_us=readings, missing_module_error=output["stderr"].strip() ==
                "frugal-rsi: invalid or unavailable input (ModuleNotFoundError)")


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
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    history = json.loads(git("show", f"{anchor}:rsi/state.json"))
    chosen = ("cache-capacity-replay", "sqlite-probe-wall-time", "lazy-rsi-write-backends")
    history["hypotheses"] = {key: history["hypotheses"][key] for key in chosen}
    started = perf_counter()
    rows = {name: evaluate(name, history) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        expected = contract["reference"]
        passed = all(row["code"] == contract["exit_codes"][name] and row["saved"] is (name == "record")
                     and row["modules"] == contract["modules"].get(name, [])
                     and row["escaped"] is False
                     and (row["missing_module_error"] is True if name == "blocked-record"
                          else row["digest"] == prior[expected.get(name, name)]["digest"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
