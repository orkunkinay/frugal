"""Measure shared static route tracing against repeated single-route invocations."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine import discovery
from engine.data import as_json, load
from scripts import frugal

SUITE = "shared-static-route-traces"
PROTOCOL = "rsi/batch-trace-protocol-v1.json"
HARNESS = "benchmarks/rsi_batch_trace.py"


def fixture(name, root):
    files = {"library/data.ts": "import postgres from 'postgres'; export const source = postgres;",
             "workers/poller.py": "from .shared import client\nfor i in range(4):\n    client.query(i)",
             "workers/shared.py": "import openai\nclient = openai.Client()"}
    count = 17 if name == "too-many" else 16 if name == "maximum" else 4
    routes = [f"app/api/route-{index}/route.ts" for index in range(count)]
    for route in routes:
        files[route] = "import {source} from '../../../library/data';\nexport function GET() { return source; }"
    if name == "scheduled":
        files["api/private.ts"] = "import postgres from 'postgres';"
        files["vercel.json"] = as_json(dict(
            crons=[dict(path="/api/route-0", schedule="0 0 * * *")],
            schedules={"job": dict(schedule="0 * * * *", function="api/private")},
            functions={"api/private.ts": {"experimentalTriggers": [{"type": "schedule/v1beta"}]}}))
        routes = [routes[0], "api/private.ts", routes[1]]
    elif name == "single":
        routes = routes[:1]
    elif name == "mixed":
        routes += ["workers/poller.py"]
    elif name == "duplicate":
        routes = [routes[0], routes[0]]
    elif name == "unknown":
        routes = [routes[0], "app/api/unmapped/route.ts"]
    for filename, source in files.items():
        file = root / filename
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source)
    args = ["--max-files", "1", "--max-depth", "0"] if name == "limited" else []
    return routes, args


def invoke(args):
    result, code = frugal.run(frugal.cli().parse_args(args))
    if code:
        raise ValueError("trace did not return successfully")
    return result


def evaluate(name, baseline):
    real_scan = discovery.scan
    edge_walks = 0

    class Edges(list):
        def __iter__(self):
            nonlocal edge_walks
            edge_walks += 1
            return super().__iter__()

    def scan(*args, **kwargs):
        report = real_scan(*args, **kwargs)
        report["graph"]["edges"] = Edges(report["graph"]["edges"])
        return report

    with TemporaryDirectory() as directory:
        folder = Path(directory).resolve()
        routes, args = fixture(name, folder)
        command = ["trace", str(folder)]
        with patch("engine.discovery.read_source", wraps=discovery.read_source) as reads, +                patch("engine.discovery.scan", new=scan):
            try:
                if baseline:
                    report = [invoke([*command, entry, *args]) for entry in routes]
                else:
                    result = invoke([*command, *routes, *args])
                    report = [result] if len(routes) == 1 else [result["traces"][entry] for entry in routes]
                error = None
            except ValueError as problem:
                report, error = None, str(problem)
    return dict(source_reads=reads.call_count, edge_walks=edge_walks, error=error,
                digest=hashlib.sha256(as_json(report).encode()).hexdigest(), requested=len(routes))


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
    started = perf_counter()
    rows = {name: evaluate(name, args.baseline_only) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all([row["source_reads"], row["edge_walks"]] == contract["effort"][name]
                     and (row["error"] == contract["invalid"][name] if name in contract["invalid"] else
                          row["error"] == prior[name]["error"] and row["digest"] == prior[name]["digest"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
