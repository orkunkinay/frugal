"""Compare local scan CPU time and peak Python allocations across pinned revisions."""

import argparse
import gc
from itertools import permutations
from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns, process_time_ns
import tracemalloc
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json
from engine.git_access import local_git_environment

REVISIONS = {
    "original": "1061d2bae051e1b962f560014e8a4b94000425ea",
    "with_cache": "a34973094ef4641a685c175c27c0ca153ffc6d5c",
    "with_prefix_screen": "e6ab0f98eaeeef02ec83d64a4b07573d2301861f",
}
COHORTS = ("repeated", "unique", "mixed", "leading_wildcard")
FILES = 240


def load_scanner(name, commit):
    module = ModuleType(f"engine.{name}")
    module.__package__ = "engine"
    code = subprocess.check_output(
        ["git", "--no-replace-objects", "show", f"{commit}:engine/discovery.py"],
        cwd=ROOT, env=local_git_environment(), timeout=10,
    )
    exec(compile(code, f"{commit}:engine/discovery.py", "exec"), module.__dict__)
    return module.scan


def fixture(root, cohort):
    root.mkdir()
    aliases = {"*": ["lib/*"]} if cohort == "leading_wildcard" else {"@/*": ["lib/*"]}
    (root / "tsconfig.json").write_text(as_json({"compilerOptions": {"paths": aliases}}), encoding="utf-8")
    library = root / "lib"
    library.mkdir()
    for number in range(4):
        (library / f"x{number}.ts").write_text("export const result = 1;\n", encoding="utf-8")
    for index in range(FILES):
        directory = root / f"app-{index % 8}"
        directory.mkdir(exist_ok=True)
        imports = [] if cohort == "unique" else [f'import "@/x{number}";' for number in range(4)]
        for number in range(8):
            repeated = cohort in {"repeated", "leading_wildcard"} or (cohort == "mixed" and number % 2 == 0)
            suffix = number if repeated else index * 8 + number
            imports.append(f'import "@unrelated/package{suffix}";')
        (directory / f"page-{index:03d}.ts").write_text("\n".join(imports) + "\n", encoding="utf-8")


def measure(root, scans, repeats):
    reports = [scan(root) for scan in scans.values()]
    if any(report != reports[0] for report in reports[1:]):
        raise ValueError("scanner reports differ")
    cpu = {name: [] for name in scans}
    wall = {name: [] for name in scans}
    orders = tuple(permutations(scans))
    for trial in range(repeats):
        for name in orders[trial % len(orders)]:
            gc.collect()
            process, elapsed = process_time_ns(), perf_counter_ns()
            scans[name](root)
            cpu[name].append(round((process_time_ns() - process) / 1e6, 3))
            wall[name].append(round((perf_counter_ns() - elapsed) / 1e6, 3))
    result = {}
    for name, scan in scans.items():
        gc.collect()
        tracemalloc.start()
        try:
            scan(root)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        result[name] = dict(cpu_ms=cpu[name], cpu_median_ms=median(cpu[name]), wall_ms=wall[name],
                            wall_median_ms=median(wall[name]), peak_python_bytes=peak)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", choices=(6, 12, 18, 24), type=int, default=12)
    args = parser.parse_args()
    scans = {name: load_scanner(name, revision) for name, revision in REVISIONS.items()}
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        results = {}
        for cohort in COHORTS:
            folder = root / cohort
            fixture(folder, cohort)
            results[cohort] = measure(folder, scans, args.repeats)
    print(as_json(dict(version=1, kind="local-profile", revisions=REVISIONS, results=results, files=FILES,
                       repeats=args.repeats, platform=f"{platform.system()} {platform.machine()}",
                       python=platform.python_version())))


if __name__ == "__main__":
    main()
