"""Compare uncalled JavaScript closure findings with counted local executions."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_js_iteration import counted_work
from engine.discovery import scan

SUITE = "unused-loop-closure-signal"
PROTOCOL = "rsi/js-unused-closure-protocol-v1.json"
HARNESS = "benchmarks/rsi_js_unused_closure.py"
COUNT_HARNESS = "benchmarks/rsi_js_iteration.py"

CASES = {
    "unused-expression": "for (const item of items) { const later = () => db.query(item); }",
    "unused-block": "for (const item of items) { const later = async () => {\n await fetch(item);\n }; }",
    "unused-sibling": "for (const item of items) { let later = x => db.query(x); String(item); }",
    "unused-parameters": "for (const item of items) { const later = (x = db.query(item)) => x; }",
    "unused-callback-block": "items.forEach(item => { const later = () => db.query(item); });",
    "direct-nearby": "for (const item of items) { const later = () => db.query(item); await fetch(item); }",
    "used-inline": "for (const item of items) { const later = () => db.query(item); later(); }",
    "used-alias": "for (const item of items) { const later = () => db.query(item); const alias = later; alias(); }",
    "escapes": "const pending = [];\nfor (const item of items) { const later = () => db.query(item); pending.push(later); }\nfor (const call of pending) call();",
    "iife": "for (const item of items) { const result = (() => db.query(item))(); }",
    "template-use": "for (const item of items) { const later = () => db.query(item); String(`${later()}`); }",
    "escaped-identifier": r"for (const item of items) { const later = () => db.query(item); lat\u0065r(); }",
    "direct-eval": "for (const item of items) { const later = () => db.query(item); eval('later()'); }",
    "asi-follow-up": "for (const item of items) { const later = () => db.query(item)\n db.query(item); }",
    "comma-follow-up": "for (const item of items) { const later = () => db.query(item), result = db.query(item); }",
    "nested-iteration": "for (const item of items) { const later = () => [item].map(x => db.query(x)); }",
    "dead-call-chain": "for (const item of items) { const later = () => db.query(item); const other = () => later(); }",
    "hoisted-var": "for (const item of items) { var later = () => db.query(item); }",
    "quiet": "for (const item of items) { String(item); }",
}


def measure(contract):
    calls = counted_work(CASES)
    rows = {}
    with TemporaryDirectory() as scratch:
        for name in contract["scenarios"]:
            root = Path(scratch) / name
            root.mkdir()
            (root / "worker.js").write_text(CASES[name])
            result = scan(root)
            lines = sorted(row["line"] for row in result["findings"] if row["rule"] == "loop-query")
            rows[name] = dict(calls=calls[name], lines=lines, files=result["files"], truncated=result["truncated"])
    return rows


def compare(rows, baseline, contract):
    for key, row in rows.items():
        prior = baseline[key]
        if any(row[field] != prior[field] for field in ("calls", "files", "truncated")):
            return False
        if row["calls"][1] > row["calls"][0] or key in contract["conservative"]:
            if not row["lines"] or len(row["lines"]) > len(prior["lines"]):
                return False
        elif row["lines"]:
            return False
    return sum(bool(baseline[key]["lines"]) and not row["lines"] for key, row in rows.items()) >= contract["minimum_removed"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(COUNT_HARNESS,))
