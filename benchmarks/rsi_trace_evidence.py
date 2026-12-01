"""Count evidence row reads across independently bounded static route traces."""

import argparse
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load, number
from engine.trace import trace_many

SUITE = "trace-evidence-sharing"
PROTOCOL = "rsi/trace-evidence-protocol-v1.json"
HARNESS = "benchmarks/rsi_trace_evidence.py"


def inventory(name):
    routes = [f"app/route-{i}/page.tsx" for i in range(16 if name in {"sparse", "dense"} else 3)]
    if name == "single":
        routes = routes[:1]
    nodes = [dict(id="entry:" + route, kind="entrypoint") for route in routes]
    edges = []
    providers = {"postgres": [], "vercel": []}
    findings = []
    settings = {}

    def edge(source, target, relation):
        edges.append(dict(source=source, target=target, relationship=relation))

    for index, route in enumerate(routes):
        edge("entry:" + route, "service:vercel", "possible-host")
        edge("file:" + route, "file:shared.ts", "imports")
        edge("file:" + route, f"file:route-{index}.ts", "imports")
        edge("file:shared.ts", f"file:deep-{index}.ts", "imports")
    edge("service:postgres", "meter:postgres/reads", "possible-meter")
    edge("service:vercel", "meter:vercel/invocations", "possible-meter")
    edge("schedule:vercel.json", "entry:" + routes[0], "possible-target")
    edge("schedule-beta:vercel.ts", "entry:" + routes[-1], "possible-target")
    if name == "host-only":
        return nodes, edges, providers, findings, routes, settings
    if name == "unknown":
        routes.append("unknown.ts")
    if name == "traversal":
        settings.update(max_files=2, max_depth=1)
    width = 12_000 if name == "dense" else 3_000 if name == "sparse" else 45
    for i in range(width):
        path = "shared.ts" if name == "dense" else f"off-route/{i}.ts"
        if name != "dense" and i % 11 == 0 and i < 100:
            path = ("shared.ts", "route-0.ts", "deep-2.ts", routes[-1])[i % 4]
        if name != "dense" or i % 12 == 0:
            providers["postgres"].append(dict(path=path, line=i + 1, kind="import"))
        findings.append(dict(path=path, line=width - i, rule="authored-order", confidence="medium",
                             impact="high", evidence="Synthetic source observation"))
    for i in (2, 1):
        providers["postgres"].insert(0, dict(path="route-0.ts", line=2, kind=f"tied-{i}"))
        providers["postgres"].append(dict(path="shared.ts", line=1, kind=f"tied-{i}"))
    return nodes, edges, providers, findings, routes, settings


def run_case(name):
    nodes, edges, providers, findings, routes, settings = inventory(name)
    reads = 0

    class CountedRow(dict):
        def __getitem__(self, key):
            nonlocal reads
            if key == "path":
                reads += 1
            return super().__getitem__(key)

    raw = dict(version=1, graph=dict(nodes=nodes, edges=edges), providers=providers, findings=findings,
               scope="repository", truncated=False, skipped=2)
    counted = dict(raw, providers={key: list(map(CountedRow, items)) for key, items in providers.items()},
                   findings=list(map(CountedRow, findings)))

    def invoke(report):
        try:
            return trace_many(report, routes, **settings), None
        except ValueError as problem:
            return None, str(problem)

    result, error = invoke(counted)
    times = []
    for _ in range(5):
        started = perf_counter_ns()
        invoke(raw)
        times.append(perf_counter_ns() - started)
    return dict(reads=reads, error=error, digest=hashlib.sha256(as_json(result).encode()).hexdigest(),
                median_us=round(median(times) / 1000))


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter_ns()
    rows = {name: run_case(name) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["digest"] == baseline[name]["digest"] and row["error"] == baseline[name]["error"]
                     and row["reads"] <= number(contract["target_max_ratio"].get(name, 1)) * baseline[name]["reads"]
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter_ns() - started) / 1_000_000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
