"""Compare bounded unbraced loop discovery with actual local call counts."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.rsi_js_iteration import counted_work
from engine.data import as_json, load
from engine.discovery import scan

SUITE = "javascript-unbraced-loop-work"
PROTOCOL = "rsi/js-unbraced-protocol-v1.json"
HARNESS = "benchmarks/rsi_js_unbraced.py"
COUNT_HARNESS = "benchmarks/rsi_js_iteration.py"

CASES = {
    "of": "for (const item of items) db.query(item);",
    "await": "for (const item of items) await fetch(item);",
    "classic": "for (let i = 0; i < items.length; i++) db.query(items[i]);",
    "in": "for (const item in items) db.query(item);",
    "async-iterator": "for await (const item of items) await fetch(item);",
    "void": "for (const item of items) void fetch(item);",
    "body-next-line": "for (const item of items)\n    await db.query(item);",
    "braced": "for (const item of items) { await db.query(item); }",
    "iterator-setup": "for (const item of db.query('setup')) String(item);",
    "next-statement": "for (const item of items) String(item);\ndb.query('once');",
    "automatic-semicolon": "for (const item of items) String(item)\nawait fetch('once');",
    "empty-statement": "for (const item of items) ; db.query('once');",
    "deferred": "const ignore = fn => null;\nfor (const item of items) ignore(() => db.query(item));",
    "guarded": "for (const item of items) if (item[0] >= 1) db.query(item);",
}


def measure(name, calls):
    with TemporaryDirectory() as scratch:
        path = Path(scratch)
        (path / "worker.js").write_text(CASES[name])
        result = scan(path)
    lines = [row["line"] for row in result["findings"] if row["rule"] == "loop-query"]
    return dict(calls=calls, lines=lines, files=result["files"], truncated=result["truncated"])


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS, COUNT_HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        if path != COUNT_HARNESS:
            digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    calls = counted_work(CASES)
    rows = {name: measure(name, calls[name]) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = (all(all(row[field] == baseline[key][field] for field in ("calls", "files", "truncated"))
                      and row["lines"] == ([1] if row["calls"][1] > row["calls"][0]
                                            and key not in contract["unsupported"] else [])
                      for key, row in rows.items())
                  and sum(bool(row["lines"]) and not baseline[key]["lines"] for key, row in rows.items())
                  >= contract["minimum_new"])
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
