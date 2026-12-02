"""Measure skipped file-level lexical passes and unchanged infrastructure evidence."""

import hashlib
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_js_scan_anchors import sources as anchored_sources
from engine import discovery
from engine.data import as_json

SUITE = "javascript-marker-free-files"
PROTOCOL = "rsi/js-file-precheck-protocol-v1.json"
HARNESS = "benchmarks/rsi_js_file_precheck.py"
INPUTS = ("benchmarks/rsi_js_scan_anchors.py",)


def sources(name):
    if name == "path-only":
        return {"middleware.ts": "export const control = e => e;", "app/apples/page.tsx": "export default () => null;",
                "app/api/check/route.ts": "export const GET = () => 200;",
                "vercel.json": '{"crons":[{"path":"/api/check","schedule":"0 * * * *"}]}'}
    if name == "quoted":
        return {"a.jsx": "const val = 'setInterval(() => fetch())';", "b.ts": "// cast foo.map(x => db.query(x))",
                "c.tsx": "/* fake import from package */", "middleware.mjs": "const a = 'process.env.VERCEL_URL';"}
    if name == "large":
        return {f"chunk-{i}.mjs": "export const payload = String.raw`" + ("xß\n" * 18000) + "`;" for i in range(8)}
    return anchored_sources(name)


def evaluate(root, brief):
    original = discovery.masked_js
    calls = size = 0

    def mask(source):
        nonlocal calls, size
        calls += 1
        size += len(source.encode())
        return original(source)

    with patch.object(discovery, "masked_js", mask):
        result = discovery.scan(root, brief=brief)
    elapsed = []
    for _ in range(5):
        started = perf_counter_ns()
        discovery.scan(root, brief=brief)
        elapsed.append((perf_counter_ns() - started) / 1e6)
    return dict(mask_calls=calls, mask_bytes=size, median_ms=round(median(elapsed), 3),
                digest=hashlib.sha256(as_json(result).encode()).hexdigest())


def measure(contract):
    rows = {}
    with TemporaryDirectory() as temp:
        for name in contract["scenarios"]:
            root = Path(temp) / name
            for relative, content in sources(name).items():
                path = root / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content)
            rows[name] = {mode: evaluate(root, brief) for mode, brief in (("full", None), ("brief", 20))}
    return rows


def compare(rows, baseline, contract):
    return (all(set(row) == {"full", "brief"} and all(
        side["digest"] == baseline[key][mode]["digest"] and side["mask_calls"] == contract["mask_calls"][key]
        and side["mask_bytes"] <= baseline[key][mode]["mask_bytes"] for mode, side in row.items())
        for key, row in rows.items()) and rows["mixed"]["full"]["mask_bytes"] < baseline["mixed"]["full"]["mask_bytes"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
