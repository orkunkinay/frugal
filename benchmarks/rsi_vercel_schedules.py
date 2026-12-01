"""Replay Vercel Schedules declarations and source-only linkage."""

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

SUITE = "vercel-beta-schedules"
PROTOCOL = "rsi/vercel-schedules-protocol-v1.json"
HARNESS = "benchmarks/rsi_vercel_schedules.py"
SOURCE = "import postgres from 'postgres'; export function POST() { return new Response('ok'); }"
TRIGGER = {"experimentalTriggers": [{"type": "schedule/v1beta"}]}


def fixture(name):
    schedule = dict(schedule="0 * * * *", path="/api/work")
    config = {"schedules": {"SECRET_SCHEDULE": schedule}}
    files = {"vercel.json": config, "app/api/work/route.ts": SOURCE}
    if name == "mixed":
        config["crons"] = [{"schedule": "0 0 * * *", "path": "/api/work"}]
        config["schedules"]["extra"] = dict(schedule="0 * * * *", topic="SECRET_QUEUE")
    elif name.startswith("private") or name == "service-boundary":
        schedule.pop("path")
        schedule["function"] = "api/jobs/work"
        config["functions"] = {"api/jobs/work.ts": TRIGGER}
        files["api/jobs/work.ts"] = files.pop("app/api/work/route.ts")
        if name == "private-missing-trigger":
            config["functions"]["api/jobs/work.ts"] = {}
        if name == "private-multiple-triggers":
            config["functions"]["api/jobs/work.ts"] = {
                "experimentalTriggers": [{"type": "schedule/v1beta"}, {"type": "queue/v1beta"}]}
        if name == "private-ambiguous":
            config["functions"]["api/jobs/work.js"] = TRIGGER
            files["api/jobs/work.js"] = SOURCE
        if name == "private-source-filename":
            schedule["function"] += ".ts"
        if name == "service-boundary":
            schedule["service"] = "SECRET_SERVICE"
    elif name == "queue-only":
        schedule.pop("path")
        schedule["topic"] = "SECRET_QUEUE"
    elif name == "invalid-targets":
        config["schedules"]["too-many"] = dict(schedule="0 * * * *", path="/api/work", topic="SECRET_QUEUE")
        schedule["requestMethod"] = "DELETE"
    elif name == "rewrite":
        config["rewrites"] = [{"source": "/api/work", "destination": "/api/replaced"}]
    elif name == "sdk":
        files = {"scheduler.ts": "import { Schedules } from '@vercel/schedules'; export const client = Schedules;"}
    return files


def evaluate(name):
    with TemporaryDirectory() as location:
        root = Path(location).resolve()
        for path, value in fixture(name).items():
            file = root / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(json.dumps(value) if isinstance(value, dict) else value)
        with patch("engine.discovery.read_source", wraps=read_source) as calls:
            report = scan(root)
        private = {}
        legacy = []
        beta = []
        for edge in report["graph"]["edges"]:
            if edge["relationship"] != "possible-target":
                continue
            prefix, _, config = edge["source"].partition(":")
            target = edge["target"].removeprefix("entry:")
            (beta if prefix == "schedule-beta" else legacy).append([config, target])
            if target.startswith("api/"):
                product = trace(report, target)
                private[target] = sorted(product["services"])
        text = as_json(report)
        sdk = sorted(signal["path"] for signal in report["providers"].get("vercel", [])
                     if signal["kind"] == "schedule-sdk")
    return dict(legacy=legacy, beta=beta, schedules=report.get("vercel_schedules"), private_services=private,
                leaked=any(secret in text for secret in ("SECRET_SCHEDULE", "SECRET_QUEUE", "SECRET_SERVICE")),
                sdk=sdk, reads=calls.call_count)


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
        passed = all(row["beta"] == contract["links"].get(key, [])
                     and row["schedules"] == contract["schedules"].get(key)
                     and row["sdk"] == (["scheduler.ts"] if key == "sdk" else [])
                     and row["private_services"] == ({"api/jobs/work.ts": ["postgres", "vercel"]}
                                                    if key == "private-ready" else {})
                     and row["leaked"] is False
                     and all(row[field] == baseline[key][field] for field in ("legacy", "reads"))
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
