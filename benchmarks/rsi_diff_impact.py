"""Verify static reverse impact from a real working-tree diff."""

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

PROTOCOL = "rsi/diff-impact-protocol-v2.json"
HARNESS = "benchmarks/rsi_diff_impact.py"
A = "web/app/a/route.ts"
B = "web/app/b/route.ts"
HELPER = "web/lib/shared.ts"
NEXT = "web/lib/next.ts"
MID = "web/lib/mid.ts"
WORKER = "job/workers/sync.py"
PY_HELPER = "job/lib/helper.py"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL, timeout=15)


def write(root, filename, content):
    path = root / filename
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def fixture(root, name):
    git(root, "init")
    write(root, "web/tsconfig.json", '{"compilerOptions":{"paths":{"@/*":["./*"]}}}')
    write(root, A, "import { x } from '@/lib/shared';\nexport function GET() {}")
    write(root, B, "import { x } from '@/lib/mid';\nexport function GET() {}")
    write(root, "web/app/health/route.ts", "export function GET() {}")
    write(root, HELPER, "import './next';\nexport const x=1;")
    write(root, NEXT, "import './shared';")
    write(root, MID, "import './next';")
    write(root, WORKER, "from ..lib.helper import task\n")
    write(root, PY_HELPER, "def task():\n    pass\n")
    git(root, "add", ".")
    git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-m", "Freeze local fixture")
    if name == "deleted-helper":
        (root / HELPER).unlink()
        return
    filename = {"direct-route": A, "docs-only": "README.md", "relative-python": PY_HELPER}.get(name, HELPER)
    with (root / filename).open("a") as stream:
        stream.write("\n# additional evidence\n" if filename.endswith(".py") else "\n// additional evidence\n")


def expected(name):
    if name == "direct-route":
        return dict(chains={A: [A]}, unresolved=0, limited=False, files=1)
    if name == "relative-python":
        return dict(chains={WORKER: [WORKER, PY_HELPER]}, unresolved=0, limited=False, files=2)
    if name in {"deleted-helper", "docs-only"}:
        return dict(chains={}, unresolved=int(name == "deleted-helper"), limited=False, files=0)
    if name in {"depth-limit", "file-limit"}:
        return dict(chains={A: [A, HELPER]}, unresolved=0, limited=True, files=3 if name == "depth-limit" else 2)
    return dict(chains={A: [A, HELPER], B: [B, MID, NEXT, HELPER]}, unresolved=0, limited=False, files=5)


def evaluate(name, baseline):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        fixture(root, name)
        with patch("engine.discovery.read_source", wraps=discovery.read_source) as reads:
            if baseline:
                discovery.scan(root, "HEAD")
                return dict(expected=expected(name), reads=reads.call_count)
            options = {"depth-limit": ["--max-depth", "1"], "file-limit": ["--max-files", "2"]}.get(name, [])
            args = frugal.cli().parse_args(["impact", str(root), "--base", "HEAD", *options])
            output, code = frugal.run(args)
            assert code == 0 and output["scope"] == "static-diff-impact"
            rows = output["entrypoints"]
            assert all(item["relationship"] == ("direct" if len(item["via"]) == 1 else "import") for item in rows)
            result = dict(chains={item["path"]: item["via"] for item in rows}, unresolved=output["unmapped_sources"],
                          limited=output["truncated"], files=output["visited_files"])
            return dict(expected=expected(name), observed=result, reads=reads.call_count)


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
    names = load(ROOT / PROTOCOL)["suites"]["diff-entrypoint-impact"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name, args.baseline_only) for name in names}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / "rsi/evidence/diff-entrypoint-impact-baseline.json")["rows"]
        passed = all(row["observed"] == row["expected"] and row["reads"] == prior[name]["reads"] for name, row in rows.items())
    print(as_json(dict(version=1, suite="diff-entrypoint-impact", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
