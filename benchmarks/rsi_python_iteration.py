"""Compare static Python loop findings with counted work in controlled snippets."""

import argparse
from collections import Counter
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

PROTOCOL = "rsi/python-iteration-protocol-v1.json"
HARNESS = "benchmarks/rsi_python_iteration.py"
FIXTURES = {
    "ordinary-for": ("for item in items:\n    client.query(item)\n", [2]),
    "ordinary-while": ("remaining = 3\nwhile True:\n    client.query(remaining)\n    remaining -= 1\n    if not remaining:\n        break\n", [3]),
    "list-comprehension": ("rows = [client.query(item) for item in items]\n", [1]),
    "dict-filter": ("rows = {item: client.query(item)\n        for item in items if client.query(item)}\n", [1, 2]),
    "generator": ("rows = (client.query(item) for item in items)\nlist(rows)\n", [1]),
    "first-iterator": ("for row in client.query('all'):\n    pass\nrows = [row for row in client.query('again')]\n", []),
    "nested-iterator": ("for item in items:\n    for row in client.query(item):\n        pass\n", [2]),
    "later-comprehension-iterator": ("rows = [row for item in items\n        for row in client.query(item)]\n", [2]),
    "loop-else": ("for item in items:\n    pass\nelse:\n    client.query('done')\n", []),
    "function-boundary": ("for item in items:\n    def deferred():\n        client.query(item)\n", []),
}


def dynamic_counts(source):
    counts = Counter()

    class Client:
        def query(self, _):
            counts[sys._getframe(1).f_lineno] += 1
            return [0, 1]

    # Execute only the fixed synthetic cases above. Repository content is never executed.
    exec(compile(source, "<scenario>", "exec"), {"client": Client(), "items": [0, 1, 2, 3, 4]})
    return sorted((line, count) for line, count in counts.items())


def evaluate(name):
    source, expected = FIXTURES[name]
    counts = dynamic_counts(source)
    assert sorted(line for line, count in counts if count > 1) == expected
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        (root / "service.py").write_text(source, encoding="utf-8")
        findings = scan(root)["findings"]
    return dict(expected=expected, counts=counts,
                observed=sorted(item["line"] for item in findings if item["rule"] == "loop-query"),
                unbounded=sorted(item["line"] for item in findings if item["rule"] == "unbounded-loop"))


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
    names = load(ROOT / PROTOCOL)["suites"]["python-iteration-fanout"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name) for name in names}
    passed = None if args.baseline_only else all(
        row["observed"] == row["expected"] and row["unbounded"] == ([3] if name == "ordinary-while" else [])
        for name, row in rows.items())
    print(as_json(dict(version=1, suite="python-iteration-fanout", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
