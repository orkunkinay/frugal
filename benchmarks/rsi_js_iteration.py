"""Compare static JavaScript repeated-work findings with counted local calls."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.discovery import scan

SUITE = "javascript-iteration"
PROTOCOL = "rsi/javascript-iteration-protocol-v1.json"
HARNESS = "benchmarks/rsi_js_iteration.py"
FIXTURES = {
    "ordinary-for": "for (const item of items) { db.query(item); }",
    "nested-guard": """for (const item of items) {
        if (item < 0) { continue; }
        db.query(item);
    }""",
    "multiline-for": """for (
        const item of items
    ) {
        db.query(item);
    }""",
    "for-await": "for await (const item of items) { db.query(item); }",
    "arrow-expression": "items.map(item => db.query(item));",
    "async-block": """await Promise.all(items.map(async (item) => {
        if (item < 0) { return; }
        return db.query({item});
    }));""",
    "function-expression": """items.map(function lookup(item) {
        const params = {item};
        return db.query(params);
    });""",
    "destructured-arrow": "items.map(([item]) => db.query(item));",
    "input-once": "for (const item of db.query('all')) { String(item); }",
    "follow-up-once": "items.map(item => item.id); db.query('once');",
    "callback-construction": "items.map(db.query('setup') && String);",
    "map-context-once": "items.map((item) => item, db.query('context'));",
    "named-callback-once": "items.map(String); await fetch('/single');",
    "source-text": """items.forEach(item => {
        // db.query('comment');
        String("fetch('literal')");
    });""",
    "nested-deferred": "for (const item of items) { const later = () => db.query(item); }",
}


def counted_work(fixtures):
    bodies = {
        key: "async (n) => { let calls = 0; const items = Array.from({length:n}, (_, i) => [i]); "
             "const db = {query: () => {calls++; return [1, 2];}}; "
             "const fetch = async () => {calls++; return null;};\n" + body + "\nreturn calls; }"
        for key, body in fixtures.items()
    }
    code = "const replay = {" + ",".join(f"{json.dumps(key)}: {body}" for key, body in bodies.items()) + "};\n" + """
    (async () => {
        const result = {};
        for (const [name, run] of Object.entries(replay)) result[name] = [await run(2), await run(5)];
        console.log(JSON.stringify(result));
    })().catch(error => { console.error(error); process.exitCode = 1; });
    """
    # Execute only the fixed synthetic snippets in this runner.
    return json.loads(subprocess.check_output(["node", "-"], input=code.encode(), timeout=10))


def evaluate(name, counts):
    with TemporaryDirectory() as location:
        root = Path(location).resolve()
        (root / "worker.js").write_text(FIXTURES[name])
        findings = scan(root)["findings"]
    return dict(calls=counts, repeated=counts[1] > counts[0],
                lines=sorted(row["line"] for row in findings if row["rule"] == "loop-query"))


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
    counts = counted_work(FIXTURES)
    rows = {name: evaluate(name, counts[name]) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["calls"] == baseline[name]["calls"]
                     and row["repeated"] is contract["repeated"][name]
                     and (len(row["lines"]) <= len(baseline[name]["lines"]) if name in contract["limitations"]
                          else row["lines"] == ([1] if row["repeated"] else []))
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
