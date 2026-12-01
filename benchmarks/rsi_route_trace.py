"""Verify static billable service paths on a small multi-application repository."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.discovery import scan
from scripts import frugal

PROTOCOL = "rsi/route-trace-protocol-v1.json"
HARNESS = "benchmarks/rsi_route_trace.py"
CATALOG = "web/app/catalog/route.ts"
UPLOAD = "web/app/upload/route.ts"
WORKER = "worker/workers/feed.ts"
SHARED = "web/lib/shared.ts"
DB = "web/lib/db.ts"
GLOBAL = ["hosted-cache", "object-storage", "postgres", "supabase", "vercel"]


def fixture(root):
    sources = {
        "web/vercel.json": "{}",
        "web/tsconfig.json": '{"compilerOptions":{"paths":{"@/*":["./*"]}}}',
        CATALOG: "import { items } from '@/lib/shared';\nexport function GET() { return items; }",
        SHARED: "import sql from 'postgres';\nimport { getRows } from './db';\nexport const items = getRows(sql);",
        DB: "import { createClient } from '@supabase/supabase-js';\nimport './shared';\nexport const getRows = db => db.select('*');",
        UPLOAD: "import { S3Client } from '@aws-sdk/client-s3';\nexport function POST() {}",
        WORKER: "import { Redis } from '@upstash/redis';\nexport function run() {}",
    }
    for name, data in sources.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(data, encoding="utf-8")


def expected(name):
    if name == "unknown-entry":
        return {"error": "unknown entrypoint"}
    if name == "upload":
        return dict(files=1, truncated=False, services={"vercel": [UPLOAD], "object-storage": [UPLOAD]}, findings=[])
    if name == "worker":
        return dict(files=1, truncated=False, services={"hosted-cache": [WORKER]}, findings=[])
    result = dict(files=3, truncated=False, services={
        "vercel": [CATALOG], "postgres": [CATALOG, SHARED], "supabase": [CATALOG, SHARED, DB]},
        findings=[["wildcard-select", [CATALOG, SHARED, DB]]])
    if name in {"bounded-depth", "bounded-files"}:
        result.update(truncated=True, findings=[])
        result["services"].pop("supabase")
        result["files"] = 2
        if name == "bounded-depth":
            result["services"].pop("postgres")
            result["files"] = 1
    return result


def evaluate(root, name):
    entry = {"upload": UPLOAD, "worker": WORKER, "unknown-entry": "the-missing-route.ts"}.get(name, CATALOG)
    options = {"bounded-depth": ["--max-depth", "0"], "bounded-files": ["--max-files", "2"]}.get(name, [])
    args = frugal.cli().parse_args(["trace", str(root), entry, *options])
    try:
        report, status = frugal.run(args)
    except ValueError:
        return {"error": "unknown entrypoint"}
    assert status == 0
    assert report["scope"] == "static-imports" and report["entrypoint"] == entry
    expected_meter = {"vercel": "origin_gb", "postgres": "db_queries", "supabase": "egress_gb",
                      "object-storage": "storage_requests", "hosted-cache": "cache_commands"}
    for key, evidence in report["services"].items():
        assert expected_meter[key] in evidence["meters"]
        assert evidence["kind"] == ("possible-host" if key == "vercel" else "import")
        assert (evidence["line"] is None) == (key == "vercel")
    return dict(files=report["files"], truncated=report["truncated"],
                services={key: value["via"] for key, value in report["services"].items()},
                findings=[[entry["rule"], entry["via"]] for entry in report["findings"]])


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
    names = load(ROOT / PROTOCOL)["suites"]["route-meter-trace"]["scenarios"]
    started = perf_counter()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        fixture(root)
        assert sorted(scan(root)["providers"]) == GLOBAL
        rows = {name: dict(expected=expected(name), observed=None if args.baseline_only else evaluate(root, name))
                for name in names}
    passed = None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values())
    print(as_json(dict(version=1, suite="route-meter-trace", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
