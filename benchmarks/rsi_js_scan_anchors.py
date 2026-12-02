"""Count JavaScript scanner matcher work on fixed sparse and dense repositories."""

import hashlib
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.discovery import scan

SUITE = "javascript-negative-source-fast-path"
PROTOCOL = "rsi/js-scan-anchors-protocol-v1.json"
HARNESS = "benchmarks/rsi_js_scan_anchors.py"
DISCOVERY = scan.__code__.co_filename
IDLE = "export const payload = item => ++item;\n" * 240
DENSE = """import pkg from '@supabase/supabase-js';
const a = require('./client');
const b = await import('./client');
const token = process.env.NEXT_PUBLIC_SUPABASE_URL;
setInterval(() => fetch('/tick'), 1000);
db.select('*');
db.select( \"*\" );
const params = await props.searchParams;
export const dynamic = 'force-dynamic';
fetch('/price', {cache: 'no-store'});
client.chat.completions.create({});
client.messages.create({});
client.responses.create({});
while (true) { fetch('/repeat'); }
const image = sharp('file.png');
const preview = transformImage(image);
const alternate = proxyImage(image);
for (const entry of entries) { db.findMany(entry); console.log(entry); }
items.map((item) => db.select(item));
items.forEach(item => db.query(item));
"""
SHAPES = """// \"import('ignored')\" and process.env.FAKE_VALUE
const text = \"while (true) { fetch('escaped') }\";
const pkg = require  ('./client');
for await  (const i of items) { db.query(i); }
items.map( async(x)=>await db.findMany(x));
window.setInterval  ( () => fetch('/refresh'), 1000);
fetch\n('/case', {\n cache: 'no-store'\n});
client.responses.create\n({});
"""


def sources(name):
    if name == "small":
        return {"client.js": "console.info('initialized');"}
    if name in {"idle-files", "mixed"}:
        files = {f"site/block{i}.js": IDLE for i in range(80)}
        if name == "mixed":
            files.update({"app/api/image/route.ts": DENSE, "app/mobile/page.tsx": SHAPES})
        return files
    if name == "dense":
        return {f"app/p{i}/page.tsx": DENSE * 20 for i in range(16)}
    if name == "route-anchors":
        return {"app/list/page.tsx": DENSE, "app/api/feed/route.ts": DENSE, "client.ts": DENSE,
                "queries.ts": "export const load = () => db.query();",
                "package.json": '{"dependencies":{"@supabase/supabase-js":"x"}}'}
    if name == "types-and-spaces":
        return {"client.mjs": SHAPES, "middleware.ts": "export const next = (event: Event) => event;"}
    return {"worker.js": "setInterval(() => 1, 1000);\n" * 257 + SHAPES}


def count_scan(root, brief):
    passes = 0

    def profiler(frame, event, arg):
        nonlocal passes
        if event == "c_call" and getattr(arg, "__name__", None) in {"finditer", "search"}:
            origin = frame if frame.f_code.co_filename == DISCOVERY else frame.f_back
            if origin is not None and origin.f_code.co_filename == DISCOVERY and isinstance(arg.__self__, re.Pattern):
                passes += 1

    existing = sys.getprofile()
    sys.setprofile(profiler)
    try:
        result = scan(root, brief=brief)
    finally:
        sys.setprofile(existing)
    return result, passes


def evaluate(root, brief):
    result, calls = count_scan(root, brief)
    samples = []
    for _ in range(5):
        started = perf_counter_ns()
        scan(root, brief=brief)
        samples.append((perf_counter_ns() - started) / 1e6)
    return dict(regex_passes=calls, digest=hashlib.sha256(as_json(result).encode()).hexdigest(),
                truncated=result["truncated"], median_ms=round(median(samples), 3))


def measure(contract):
    rows = {}
    with TemporaryDirectory() as directory:
        for name in contract["scenarios"]:
            root = Path(directory) / name
            for key, source in sources(name).items():
                path = root / key
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source)
            rows[name] = {scope: evaluate(root, brief) for scope, brief in (("full", None), ("brief", 64))}
    return rows


def compare(rows, baseline, contract):
    return all(all(report["digest"] == baseline[name][scope]["digest"] and
                   report["truncated"] == baseline[name][scope]["truncated"] and
                   100 * report["regex_passes"] <= baseline[name][scope]["regex_passes"] * (
                       contract["max_ratio_percent"] if name in contract["reduced"] else 100)
                   for scope, report in row.items()) for name, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
