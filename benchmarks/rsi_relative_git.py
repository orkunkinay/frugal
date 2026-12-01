"""Compare Git process count and inventory accuracy across repository roots."""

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

PROTOCOL = "rsi/git-relative-protocol-v1.json"
HARNESS = "benchmarks/rsi_relative_git.py"


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL, timeout=15)


def write(root, name, value):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding="utf-8")


def fixture(name, folder):
    root = folder / ("repository\n" if name == "newline-in-root" else "ordinary root")
    root.mkdir()
    if name == "non-git":
        return root, "HEAD", None
    git(root, "init")
    original = [".gitignore", "app/change.ts", "app/remove.ts", "api/app/change.ts", "app/unchanged.ts", "app/space tab\tline\n.ts"]
    for item in original:
        write(root, item, "*.discard\n" if item == ".gitignore" else "original\n")
    git(root, "add", ".")
    git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
        "-c", "commit.gpgsign=false", "commit", "-m", "Freeze local fixture")
    if name == "invalid-ref":
        return root, "--not-a-valid-commit", None
    changed = ["app/change.ts", "api/app/change.ts", "app/space tab\tline\n.ts", "app/add.ts"]
    for item in changed:
        write(root, item, "different\n")
    write(root, "app/temp.discard", "ignored\n")
    git(root, "add", "app/change.ts")
    (root / "app/remove.ts").unlink()
    changed.append("app/remove.ts")
    if name == "nested":
        return root / "app", "HEAD", sorted(item.removeprefix("app/") for item in changed if item.startswith("app/"))
    return root, "HEAD", sorted(changed)


def inventory(root, ref):
    try:
        return sorted(discovery.changed_paths(root, ref))
    except ValueError:
        return None


def measure(name):
    with TemporaryDirectory() as tmp:
        root, ref, expected = fixture(name, Path(tmp).resolve())
        with patch("engine.discovery.subprocess.run", wraps=subprocess.run) as invocation:
            actual = inventory(root, ref)
        samples = []
        for _ in range(5):
            start = perf_counter_ns()
            inventory(root, ref)
            samples.append(round((perf_counter_ns() - start) / 1000, 1))
        return dict(paths=actual, expected=expected, processes=invocation.call_count,
                    median_us=median(samples), samples_us=samples)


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
    names = load(ROOT / PROTOCOL)["suites"]["relative-git-inventory"]["scenarios"]
    started = perf_counter()
    rows = {name: measure(name) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/relative-git-inventory-baseline.json")["rows"]
        passed = all(row["paths"] == row["expected"]
                     and row["processes"] == (baseline[name]["processes"] if row["expected"] is None else 3)
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite="relative-git-inventory", protocol_anchor=anchor,
                       protocol_digest=digest.hexdigest(), candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
