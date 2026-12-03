"""Measure local route lesson retrieval CPU and Python allocation overhead."""

from pathlib import Path
import platform
from statistics import median
import subprocess
import sys
from time import process_time_ns
import tracemalloc
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.rsi_route_context_allocation import encoded_selection, fixture
from engine.data import as_json
from engine.git_access import local_git_environment

REVISIONS = dict(greedy="6c4b3455b6169c768eac3cd10212194868b25883",
                 allocated="4a33b757a6739db3d6d33a558f695aa14cadda2d")
REPEATS = 12
CALLS = 200


def load_retriever(name, revision):
    path = "scripts/rsi.py"
    module = ModuleType(name)
    module.__file__ = str(ROOT / path)
    source = subprocess.check_output(["git", "--no-replace-objects", "show", f"{revision}:{path}"],
                                     cwd=ROOT, env=local_git_environment(), timeout=10)
    exec(compile(source, f"{revision}:{path}", "exec"), module.__dict__)
    return module.retrieve_trace_bundle


def workload(name):
    if name == "maximum-width":
        support, lengths, limit = [1] * 16, list(range(16, 0, -1)), 10
        cap = list(range(8, 16))
    else:
        support, lengths, limit = [3, 2, 2], [190, 5, 5], 3 if name == "capped-all-fit" else 2
        cap = [0, 1, 2] if name == "capped-all-fit" else [0]
    knowledge, _, traces = fixture(support, lengths, "word")
    budget = (len(encoded_selection(knowledge, [f"lesson-{index:02}" for index in cap]))
              if name != "uncapped" else None)
    return knowledge, traces, (), limit, (), set(), budget


def profile(retrievers, args):
    samples = {name: [] for name in retrievers}
    names = tuple(retrievers)
    for trial in range(REPEATS):
        for name in (names if trial % 2 == 0 else names[::-1]):
            retrieve = retrievers[name]
            process = process_time_ns()
            for _ in range(CALLS):
                retrieve(*args)
            samples[name].append(round((process_time_ns() - process) / CALLS / 1000, 3))
    rows = {}
    for name, retrieve in retrievers.items():
        tracemalloc.start()
        try:
            report = retrieve(*args)
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        rows[name] = dict(cpu_median_us=median(samples[name]), cpu_samples_us=samples[name],
                          peak_python_bytes=peak, coverage=sum(value is not None for value in report["trace_lessons"].values()),
                          lesson_bytes=len(as_json(report["lessons"])))
    return rows


def main():
    retrievers = {key: load_retriever(key, rev) for key, rev in REVISIONS.items()}
    results = {name: profile(retrievers, workload(name)) for name in
               ("uncapped", "capped-all-fit", "capped-improves", "maximum-width")}
    print(as_json(dict(version=1, kind="local-profile", revisions=REVISIONS, results=results,
                       repeats=REPEATS, calls_per_sample=CALLS, python=platform.python_version(),
                       platform=f"{platform.system()} {platform.machine()}")))


if __name__ == "__main__":
    main()
