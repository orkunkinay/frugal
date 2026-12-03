"""Check bounded, redacted discovery of native Vercel image settings."""

from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json

SUITE = "vercel-image-declaration-evidence"
PROTOCOL = "rsi/vercel-image-discovery-protocol-v1.json"
HARNESS = "benchmarks/rsi_vercel_image_discovery.py"
REPORT = "vercel_image_optimization"


def fixture(name):
    config = {
        "images": {
            "sizes": [1920, 640, 1080, 640],
            "qualities": [90, 75],
            "formats": ["image/webp", "image/avif"],
            "minimumCacheTTL": 1200,
            "remotePatterns": [{"hostname": "sensitive-host", "search": "sensitive-search"}],
            "localPatterns": [{"pathname": "sensitive-file-prefix"}],
        },
        "crons": [{"path": "/api/update", "schedule": "0 0 * * *"}],
    }
    standard = {"vercel.json": json.dumps(config), "app/api/update/route.ts": "export async function GET() {}"}
    if name in {"complete", "focused"}:
        return standard
    if name == "plain":
        return {"vercel.json": '{"headers":[]}'}
    if name == "missing-widths":
        return {"vercel.json": '{"images":{"qualities":[75],"minimumCacheTTL":0}}'}
    if name == "wrong-types":
        return {"vercel.json": json.dumps({"images": {
            "sizes": [True, 500], "qualities": [0, 65], "formats": ["image/webp", "sensitive-format"],
            "minimumCacheTTL": -1, "localPatterns": ["sensitive-local"], "remotePatterns": {},
        }})}
    if name == "empty-patterns":
        return {"vercel.json": '{"images":{"sizes":[320],"localPatterns":[],"remotePatterns":[]}}'}
    if name == "invalid-object":
        return {"vercel.json": '{"images":null}'}
    if name == "invalid-document":
        return {"vercel.json": '{"images":{"sizes": [320, }}'}
    if name == "nested":
        return {"app/vercel.json": '{"images":{"sizes":[960],"minimumCacheTTL":60}}',
                "different.json": '{"images":{"sizes":[1280]}}', "next.config.js": 'export default {images:{deviceSizes:[1920]}}'}
    if name == "unsupported-controls":
        return {"vercel.json": json.dumps({"images": {
            "sizes": list(range(1, 66)), "qualities": [75], "formats": ["image/webp"],
            "contentSecurityPolicy": "sensitive-csp",
        }})}
    return {f"app-{index:03d}/vercel.json": '{"images":{"sizes":[320]}}' for index in range(68)}


def case(name):
    files = fixture(name)
    with TemporaryDirectory(prefix="frugal-vercel-images-") as path:
        root = Path(path).resolve()
        for relative, content in files.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        touched = []
        reader = discovery.read_source

        def counted_read(path):
            touched.append(path.relative_to(root).as_posix())
            return reader(path)

        focused = name == "focused"
        base = "baseline" if focused else None
        with patch.object(discovery, "read_source", side_effect=counted_read), patch.object(
            discovery, "changed_paths", return_value={"vercel.json"}
        ):
            full = discovery.scan(root, base, focus=focused)
            reads = list(touched)
            touched.clear()
            brief = discovery.scan(root, base, focus=focused, brief=3)
            brief_reads = list(touched)
        private = "sensitive-" not in as_json(full)
        settings = full.pop(REPORT, None)
        omitted = full.pop(REPORT + "_omitted", 0)
    fingerprint = sha256(as_json([full, brief]).encode()).hexdigest()
    return dict(settings=settings, omitted=omitted, scanned=reads, brief_reads=brief_reads,
                unaffected_report=fingerprint, private=private, crons=len(full.get("cron_jobs", [])))


def measure(contract):
    return {name: case(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    stable = {"scanned", "brief_reads", "private", "unaffected_report", "crons"}
    for name, expected in contract["expected"].items():
        row, old = rows[name], baseline[name]
        if not (row["settings"] == expected and row["omitted"] == old["omitted"] == 0
                and old["settings"] is None and row["private"] and all(row[key] == old[key] for key in stable)):
            return False
    large, previous = rows["report-cap"], baseline["report-cap"]
    return (len(large["settings"]) == contract["cap"] and large["omitted"] == 68 - contract["cap"]
            and previous["settings"] is None and previous["omitted"] == 0 and large["private"]
            and all(large[key] == previous[key] for key in stable))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
