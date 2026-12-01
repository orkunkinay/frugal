"""Exercise wider-review signals using changed-file evidence only."""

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

PROTOCOL = "rsi/focused-coverage-protocol-v1.json"
HARNESS = "benchmarks/rsi_focus_coverage.py"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL, timeout=15)


def write(root, name, text):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read(root, focused):
    with patch("engine.discovery.read_source", wraps=discovery.read_source) as instrument:
        result = discovery.scan(root, "HEAD", focus=focused)
    summary = discovery.brief_scan(result, 3)
    reasons = result.pop("review_reasons", {})
    return dict(reasons=reasons, brief_reasons=summary.get("review_reasons", {}),
                digest=hashlib.sha256(as_json(result).encode()).hexdigest(), reads=instrument.call_count)


def evaluate(name):
    with TemporaryDirectory() as directory:
        repo = Path(directory).resolve()
        git(repo, "init")
        write(repo, "web/vercel.json", '{"crons":[]}')
        write(repo, "web/app/page.tsx", "export default function Page() {}\n")
        write(repo, "web/packages/common.ts", "export const interval = 30;\n")
        write(repo, "web/package.json", '{"dependencies":{"@supabase/supabase-js":"*"}}')
        git(repo, "add", ".")
        git(repo, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-m", "Freeze local fixture")
        if name == "docs-only":
            write(repo, "docs/Dockerfile.md", "Documentation.\n")
        if name in {"isolated-source", "mixed-change"}:
            write(repo, "web/app/page.tsx", "setInterval(() => fetch('/data'), 1000);\n")
        if name in {"dependency-change", "mixed-change"}:
            write(repo, "web/pnpm-lock.yaml", "lockfileVersion: 9.0\n")
            write(repo, "jobs/pyproject.toml", "[project]\nname='worker'\n")
        if name == "deleted-host-config":
            (repo / "web/vercel.json").unlink()
        if name in {"routing-change", "mixed-change"}:
            write(repo, "web/next.config.mjs", "export default { output: 'standalone' }\n")
            write(repo, "web/tsconfig.json", "{}\n")
        if name in {"deployment-change", "mixed-change"}:
            write(repo, ".github/workflows/deploy.yml", "name: deployment fixture\n")
            write(repo, "jobs/Dockerfile", "FROM scratch\n")
            write(repo, "infra/main.tf", "# fixture\n")
        return read(repo, True), read(repo, False)


EXPECTED = {
    "docs-only": {},
    "isolated-source": {},
    "dependency-change": {"dependencies": 2},
    "deleted-host-config": {"deployment": 1},
    "routing-change": {"routing": 2},
    "deployment-change": {"deployment": 3},
    "mixed-change": {"dependencies": 2, "deployment": 3, "routing": 2},
}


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
    names = load(ROOT / PROTOCOL)["suites"]["focused-coverage"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        focused, full = evaluate(name)
        rows[name] = dict(focused=focused, full=full, expected=EXPECTED[name])
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/focused-coverage-baseline.json")["rows"]
        passed = all(row["focused"]["reasons"] == row["focused"]["brief_reasons"] == EXPECTED[name]
                     and all(row["focused"][key] == baseline[name]["focused"][key] for key in ("reads", "digest"))
                     and row["full"] == baseline[name]["full"]
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite="focused-coverage", protocol_anchor=anchor,
                       protocol_digest=digest.hexdigest(), candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
