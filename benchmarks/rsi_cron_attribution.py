"""Test static cron attribution with routing and disclosure controls."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.discovery import read_source, scan
from engine.trace import trace

SUITE = "static-cron-attribution"
PROTOCOL = "rsi/cron-attribution-protocol-v1.json"
HARNESS = "benchmarks/rsi_cron_attribution.py"
APP = "export function GET() { return Response.json({status: 'ok'}); }"
PAGES = "export default function page(req, res) { return res.status(200).json({ok:true}); }"


def cron(path):
    return {"path": path, "schedule": "0 * * * *"}


def fixture(key):
    default = {"vercel.json": {"crons": [cron("/api/refresh")]}, "app/api/refresh/route.ts": APP}
    if key == "app-handler":
        default["vercel.json"]["crons"].append(cron("/api/refresh"))
    elif key == "src-group":
        default["src/app/(internal)/api/refresh/route.js"] = default.pop("app/api/refresh/route.ts")
    elif key == "pages-index":
        default = {"vercel.json": {"crons": [cron("/api/refresh")]}, "pages/api/refresh/index.ts": PAGES}
    elif key == "nested-projects":
        default["apps/web/vercel.json"] = {"crons": [cron("/api/refresh")]}
        default["apps/web/app/api/refresh/route.ts"] = APP
    elif key == "ambiguous":
        default["app/(other)/api/refresh/route.ts"] = APP
    elif key == "routing-configured":
        default["vercel.json"]["rewrites"] = [{"source": "/api/refresh", "destination": "/api/replaced"}]
    elif key == "next-routing":
        default["next.config.js"] = "module.exports = {basePath: '/private'};"
    elif key == "unknown-path":
        default["vercel.json"]["crons"] = [cron("/api/missing")]
    elif key == "private-query":
        default["vercel.json"]["crons"] = [cron("/api/refresh?token=CONTROL_SECRET")]
    elif key == "dynamic-path":
        default["app/api/[task]/route.ts"] = default.pop("app/api/refresh/route.ts")
    elif key == "src-ignored":
        default["src/app/api/refresh/route.ts"] = default.pop("app/api/refresh/route.ts")
        default["app/api/other/route.ts"] = APP
    elif key == "beta-private":
        default["vercel.json"] = {"schedules": {"private-job": {"function": "api/job.ts", "schedule": "0 * * * *"}}}
    elif key == "no-crons":
        default["vercel.json"] = {}
    return default


def evaluate(key):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        for filename, body in fixture(key).items():
            path = root / filename
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(body) if isinstance(body, dict) else body)
        with patch("engine.discovery.read_source", wraps=read_source) as instrument:
            report = scan(root)
            full_reads = instrument.call_count
            brief = scan(root, brief=3)
            brief_reads = instrument.call_count - full_reads
        linked = [[row["source"].removeprefix("schedule:"), row["target"].removeprefix("entry:")]
                  for row in report["graph"]["edges"] if row["relationship"] == "possible-target"]
        schedules = {}
        for node in report["graph"]["nodes"]:
            if node["kind"] == "entrypoint":
                entry = node["id"].removeprefix("entry:")
                result = trace(report, entry)
                if "scheduled_by" in result:
                    schedules[entry] = result["scheduled_by"]
        return dict(linked=sorted(linked), jobs=report.get("cron_jobs"), traces=schedules,
                    reads=[full_reads, brief_reads], leaked="CONTROL_SECRET" in as_json(report),
                    brief_digest=hashlib.sha256(as_json(brief).encode()).hexdigest())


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
    rows = {key: evaluate(key) for key in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["linked"] == contract["links"].get(key, [])
                     and row["jobs"] == contract["jobs"].get(key)
                     and row["traces"] == {target: [config] for config, target in row["linked"]}
                     and row["leaked"] is False
                     and all(row[field] == baseline[key][field] for field in ("reads", "brief_digest"))
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
