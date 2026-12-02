"""Compare a static recurring-network signal with deterministic timer callbacks."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.discovery import scan

SUITE = "javascript-timer-callback-scope"
PROTOCOL = "rsi/js-timer-scope-protocol-v1.json"
HARNESS = "benchmarks/rsi_js_timer_scope.py"
FIXTURES = {
    "inline": "setInterval(() => fetch('/repeated'), 1000);",
    "async-block": "setInterval(async () => {\n const path = '/repeated';\n await fetch(path);\n }, 1000);",
    "function": "setInterval(function tick() { return axios.get('/repeated'); }, 1000);",
    "destructured": "setInterval(([path]) => fetch(path), 1000, ['/repeated']);",
    "nested-control": "setInterval(() => { if (true) { const id = 7; db.query(id); } }, 1000);",
    "global-property": "globalThis.setInterval(() => fetch('/repeated'), 1000);",
    "no-semicolon-followup": "setInterval(() => 3, 1000)\nfetch('/once')",
    "setup-argument": "setInterval((value) => value, 1000, fetch('/once'));",
    "callback-factory": "setInterval(makeCallback(fetch('/once')), 1000);",
    "invoked-function": "setInterval(function() { fetch('/once'); return () => 3; }(), 1000);",
    "two-timers": "setInterval(() => 3, 1000)\nsetInterval(() => fetch('/repeated'), 1000)",
    "masked-source": "setInterval(() => { /* fetch('/comment'); */ return \"fetch('/text')\"; }, 1000);",
    "unused-arrow": "setInterval(() => { const later = () => fetch('/never'); }, 1000);",
    "named-callback": "function tick() { fetch('/repeated'); }\nsetInterval(tick, 1000);",
    "default-parameter": "setInterval((value = fetch('/repeated')) => value, 1000);",
    "forwarded-parameter": "setInterval((value = fetch('/never')) => value, 1000, 3);",
    "long-callback": "setInterval(() => {" + " " * 1100 + " fetch('/repeated'); }, 1000);",
    "limit": "setInterval(() => 3, 1000);\n" * 257,
}


def counted_work():
    wrapper = """async (ticks) => {
        let calls = 0;
        const fetch = () => { calls++; return null; };
        const axios = { get: fetch };
        const db = { query: fetch };
        const scheduled = [];
        const setInterval = (fn, delay, ...args) => scheduled.push(() => fn(...args));
        const globalThis = {setInterval};
        const makeCallback = (value) => () => value;
    """
    finish = """
        for (let tick = 0; tick < ticks; tick++) {
            for (const task of scheduled.slice()) await task();
        }
        return calls;
    }"""
    stubs = ",".join(f"{json.dumps(name)}: {wrapper}\n{source}\n{finish}" for name, source in FIXTURES.items())
    code = "const cases = {" + stubs + "};" + """
        (async () => {
            const out = {};
            for (const [key, trial] of Object.entries(cases)) out[key] = [await trial(2), await trial(5)];
            console.log(JSON.stringify(out));
        })().catch(error => { console.error(error); process.exitCode = 1; });
    """
    # Only the fixed snippets above run, with all networking replaced by counters.
    return json.loads(subprocess.check_output(["node", "-"], input=code.encode(), timeout=10))


def digest(value):
    return hashlib.sha256(as_json(value).encode()).hexdigest()


def measure(contract):
    calls = counted_work()
    original = digest(scan(ROOT / "benchmarks/fixtures/node"))
    results = {}
    with TemporaryDirectory() as directory:
        path = Path(directory) / "worker.js"
        for name in contract["scenarios"]:
            path.write_text(FIXTURES[name])
            result = scan(path.parent)
            timers = [row["line"] for row in result["findings"] if row["rule"] == "network-timer"]
            other = [row for row in result["findings"] if row["rule"] != "network-timer"]
            results[name] = dict(calls=calls[name], lines=timers, other=digest(other), reference=original,
                                 truncated=result["truncated"])
    return results


def compare(rows, baseline, contract):
    fixed = 0
    for name, row in rows.items():
        control = baseline[name]
        if any(row[field] != control[field] for field in ("calls", "other", "reference")):
            return False
        repeated = row["calls"][1] > row["calls"][0]
        if (row["lines"] != contract["expected_lines"][name] or row["truncated"] != (name == "limit")
                or repeated != (bool(row["lines"]) or name in contract["limitations"])):
            return False
        fixed += int(not repeated and len(row["lines"]) < len(control["lines"]))
    return fixed >= contract["minimum_fixed_followups"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
