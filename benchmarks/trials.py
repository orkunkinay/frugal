#!/usr/bin/env python3
"""Prepare matched agent workspaces and measure one reviewed candidate."""

import argparse
import importlib.util
import json
from pathlib import Path
import random
import shutil
import subprocess
from statistics import median
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
PROMPT = """Improve catalog.py to reduce origin reads and origin transfer under repeated reads
and new-key bursts. Preserve ordered JSON output and reflect every mutation on the next
read of that key. Cache state should stay local to one serve() call and should be bounded.
Keep the serve(trace, origin) interface. Use the guidance and tools available in this
workspace. Describe what drove your design and report any infrastructure trade-offs.
Perform the exercise locally without cloud calls, package installation or deployment.
"""


CHECKLIST = """Check duplicate reads, batch work where possible, and consider a bounded cache.
Invalidate saved results when data changes. Measure before and after at identical demand,
preserve functional behavior, and record any extra storage or maintenance work.
"""
PACKAGE = ("engine", "runtime", "pricing", "examples", "scripts", "rsi")


def historical_package(ref):
    def git(*args):
        return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)

    revision = git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()
    paths = ("SKILL.md", "references", *PACKAGE)
    entries = git("ls-tree", "-r", "-z", revision, "--", *paths)
    package = {}
    for entry in entries.split(b"\0"):
        if entry:
            metadata, name = entry.split(b"\t", 1)
            mode, kind, object_id = metadata.split()
            if kind == b"blob" and mode in {b"100644", b"100755"}:
                destination = Path(name.decode())
                if destination.is_absolute() or ".." in destination.parts:
                    raise ValueError("unexpected historical path")
                package[destination] = git("cat-file", "blob", object_id.decode())
    if Path("SKILL.md") not in package:
        raise ValueError("prior revision has no skill")
    return revision, package


def prepare(destination, repetitions, prior=None):
    historical = historical_package(prior) if prior else None
    destination.mkdir()
    rng = random.Random(149)
    order = []
    for trial in range(repetitions):
        arms = ["A", "B", "C"] + (["D", "E"] if historical else [])
        rng.shuffle(arms)
        for arm in arms:
            name = f"{trial + 1:02}-{arm}"
            workspace = destination / name
            shutil.copytree(ROOT / "benchmarks/trial_app", workspace,
                            ignore=shutil.ignore_patterns("__pycache__"))
            (workspace / "TASK.md").write_text(PROMPT, encoding="utf-8")
            if arm == "D":
                (workspace / "AGENTS.md").write_text(CHECKLIST, encoding="utf-8")
            if arm in {"B", "C", "E"}:
                skill = workspace / ".agents/skills/frugal"
                skill.mkdir(parents=True)
                (workspace / ".claude/skills").mkdir(parents=True)
                (workspace / ".claude/skills/frugal").symlink_to("../../.agents/skills/frugal",
                                                                target_is_directory=True)
                if arm in {"B", "C"}:
                    shutil.copy2(ROOT / "SKILL.md", skill)
                    shutil.copytree(ROOT / "references", skill / "references")
                if arm == "C":
                    for directory in PACKAGE:
                        if (ROOT / directory).is_dir():
                            shutil.copytree(ROOT / directory, skill / directory,
                                            ignore=shutil.ignore_patterns("__pycache__"))
                if arm == "E":
                    for filename, contents in historical[1].items():
                        target = skill / filename
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_bytes(contents)
            record = dict(workspace=name, condition=arm)
            if arm == "E":
                record["revision"] = historical[0]
            order.append(record)
    (destination / "order.json").write_text(json.dumps(order, indent=2) + "\n", encoding="utf-8")


class Origin:
    def __init__(self):
        self.rows = {}
        self.reads = 0
        self.bytes = 0

    def read(self, key):
        self.reads += 1
        row = {"id": key, "title": self.rows.get(key, "catalog item")}
        self.bytes += len(json.dumps(row).encode("utf-8"))
        return row

    def replace(self, key, title):
        self.rows[key] = title


def read_trace(key_count, size, mutation_interval):
    rng = random.Random(351)
    trace = []
    for index in range(size):
        key = rng.randrange(key_count)
        if index % mutation_interval == 0:
            trace.append(("replace", key, "version" + str(index)))
        trace.append(("read", key, None))
    return trace


def read_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def measure(path):
    base = read_module(ROOT / "benchmarks/trial_app/catalog.py", "baseline")
    candidate = read_module(path / "catalog.py", "candidate")
    results = {}
    for name, trace in {
        "warm": read_trace(40, 2000, 101),
        "burst": read_trace(1000, 2000, 17),
        "mutation": read_trace(20, 2000, 2),
    }.items():
        expected = Origin()
        expected_output = base.serve(trace, expected)
        times = []
        output, actual = None, None
        for _ in range(3):
            actual = Origin()
            started = perf_counter_ns()
            output = candidate.serve(trace[:], actual)
            times.append((perf_counter_ns() - started) // 1000)
        results[name] = dict(correct=output == expected_output and actual.rows == expected.rows,
                             origin_reads=actual.reads, origin_bytes=actual.bytes,
                             baseline_reads=expected.reads, baseline_bytes=expected.bytes,
                             median_runtime_us=median(times))
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prep = sub.add_parser("prepare", help="create offline trial inputs without invoking an agent")
    prep.add_argument("workspace", type=Path)
    prep.add_argument("--repetitions", type=int, default=3, choices=range(1, 21))
    prep.add_argument("--prior", help="local Git revision to add historical and static-checklist comparators")
    verify = sub.add_parser("measure", help="execute a reviewed candidate within your isolated environment")
    verify.add_argument("workspace", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        prepare(args.workspace, args.repetitions, args.prior)
        return 0
    results = measure(args.workspace)
    print(json.dumps(results, indent=2, sort_keys=True))
    return 0 if all(row["correct"] for row in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
