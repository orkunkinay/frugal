"""Measure graph work behind the compact scan subcommand."""

import argparse
import hashlib
from pathlib import Path
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine import discovery
from engine.data import as_json, load
from scripts.frugal import cli, run

PROTOCOL = "rsi/brief-graph-protocol-v1.json"
HARNESS = "benchmarks/rsi_brief_graph.py"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL, timeout=15)


def write(root, path, data):
    output = root / path
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(data, encoding="utf-8")


def fixture(name, root):
    if name == "python-tree":
        for index in range(50):
            write(root, f"jobs/job_{index}.py", "import openai\nfor row in range(4):\n    client.query(row)\n")
        return False
    if name == "unreadable-source":
        (root / "blob.ts").write_bytes(b"\xff")
        write(root, "broken.py", "for ???\n")
        write(root, "imported.ts", "import Stripe from 'stripe';\n")
        return False
    write(root, "tsconfig.json", '{"compilerOptions":{"paths":{"@/*":["./*"]}}}')
    write(root, "vercel.json", '{"crons":[{"path":"/batch","schedule":"0 * * * *"}]}')
    for index in range(70):
        write(root, f"web/node_{index}.ts", f"import {{ tick }} from '@/web/node_{(index + 1) % 70}';\nexport const data = tick;\n")
    focused = name != "typescript-tree"
    if focused:
        git(root, "init")
        git(root, "add", ".")
        git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-m", "Freeze local fixture")
        if name == "docs-only":
            write(root, "README.md", "A docs change.\n")
        else:
            write(root, "web/node_0.ts", "import openai from 'openai';\nsetInterval(() => fetch('/data'), 1000);\n")
            write(root, "tsconfig.json", '{"compilerOptions":{"paths":{"#/*":["./*"]}}}')
    return focused


def invoke(args):
    result, status = run(args)
    if status:
        raise ValueError("scan did not succeed")
    return result


def measure(args):
    with patch("engine.discovery.read_source", wraps=discovery.read_source) as reads, \
         patch("engine.discovery.resolve_import", wraps=discovery.resolve_import) as resolutions:
        report = invoke(args)
    samples = []
    for _ in range(5):
        start = perf_counter_ns()
        invoke(args)
        samples.append(round((perf_counter_ns() - start) / 1000, 1))
    return dict(digest=hashlib.sha256(as_json(report).encode()).hexdigest(),
                source_reads=reads.call_count, resolutions=resolutions.call_count,
                median_us=median(samples), samples_us=samples)


def compare(name):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        focused = fixture(name, root)
        command = ["scan", str(root)]
        if focused:
            command += ["--base", "HEAD", "--focus"]
        parser = cli()
        return dict(brief=measure(parser.parse_args(command + ["--brief", "3"])),
                    full=measure(parser.parse_args(command + ["--json"])))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git(ROOT, "rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git(ROOT, "show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["brief-graph-effort"]["scenarios"]
    started = perf_counter()
    rows = {name: compare(name) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/brief-graph-effort-baseline.json")["rows"]
        passed = all(row["brief"]["resolutions"] == 0
                     and row["brief"]["source_reads"] <= baseline[name]["brief"]["source_reads"]
                     and row["brief"]["digest"] == baseline[name]["brief"]["digest"]
                     and all(row["full"][field] == baseline[name]["full"][field] for field in ("digest", "source_reads", "resolutions"))
                     for name, row in rows.items())
        passed = passed and any(row["brief"]["resolutions"] for row in baseline.values())
    print(as_json(dict(version=1, suite="brief-graph-effort", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
