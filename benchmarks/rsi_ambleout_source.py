"""Trace reviewed Ambleout revisions from a local checkout without running the app."""

import argparse
import hashlib
from io import BytesIO
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.discovery import MAX_BYTES, is_candidate, scan
from engine.trace import trace

PROTOCOL = "rsi/ambleout-source-protocol-v1.json"
HARNESS = "benchmarks/rsi_ambleout_source.py"
ROUTES = ("area/[slug]", "category/[slug]", "whats-on/[when]")
CONFIG = ("package.json", "tsconfig.json", "next.config.ts")


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], timeout=15)


def inventory(application, revision):
    full = git(application, "rev-parse", "--verify", "--end-of-options", revision + "^{commit}").decode().strip()
    archived = git(application, "archive", "--format=tar", full, "--", "src", *CONFIG)
    if len(archived) > 8 * 1024 * 1024:
        raise ValueError("the reviewed source archive exceeds eight MiB")
    with TemporaryDirectory() as directory, tarfile.open(fileobj=BytesIO(archived)) as archive:
        root = Path(directory)
        for member in archive:
            relative = PurePosixPath(member.name)
            if (not member.isfile() or not relative.parts or relative.is_absolute()
                    or any(part.startswith(".") for part in relative.parts) or not is_candidate(relative)):
                continue
            if member.size > MAX_BYTES:
                raise ValueError("reviewed source file exceeds the scan limit")
            output = root.joinpath(*relative.parts)
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(archive.extractfile(member).read())
        started = perf_counter()
        report = scan(root)
        return report, full, round((perf_counter() - started) * 1000, 1)


def evaluate(report, prefix):
    rows = {}
    for route in ROUTES:
        path = f"{prefix}/{route}/page.tsx"
        result = trace(report, path)
        lines = sorted(item["line"] for item in report["findings"] if item["path"] == path and item["rule"] == "dynamic-page")
        rows[route] = dict(dynamic_signal=bool(lines), signal_lines=lines, postgres="postgres" in result["services"],
                           traced_files=result["files"], truncated=result["truncated"])
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--application", type=Path, required=True)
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
    contract = load(ROOT / PROTOCOL)
    started = perf_counter()
    if args.baseline_only:
        names = ("old-canonical",)
    else:
        names = contract["suites"]["ambleout-route-graph"]["scenarios"]
    reports = {}
    rows = {}
    for name in names:
        version = "before" if name == "old-canonical" else "updated"
        if version not in reports:
            reports[version] = inventory(args.application, contract["revisions"][version])
        report, revision, elapsed = reports[version]
        routes = evaluate(report, "src/app/r" if name == "updated-filtered" else "src/app")
        matches = (not report["truncated"] and report["skipped"] == 0
                   and all(row["dynamic_signal"] == (name != "updated-canonical") and row["postgres"]
                           and not row["truncated"] for row in routes.values()))
        rows[name] = dict(routes=routes, application_commit=revision, source_files=report["files"],
                          scan_elapsed_ms=elapsed, scan_skipped=report["skipped"], passes=matches)
    if args.baseline_only:
        assert rows["old-canonical"]["passes"]
    print(as_json(dict(version=1, suite="ambleout-route-graph", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))))


if __name__ == "__main__":
    main()
