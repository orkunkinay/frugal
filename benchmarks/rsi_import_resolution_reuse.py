"""Check bounded directory-scoped import resolution within graph scans."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json

SUITE = "bounded-import-resolution-reuse"
PROTOCOL = "rsi/import-resolution-reuse-protocol-v1.json"
HARNESS = "benchmarks/rsi_import_resolution_reuse.py"
SOURCE = "export const result = 1;\n"
IMPORTS = 'import "./helper";\nimport "@/shared";\nimport "@sample/remote";\n'


def aliases(folder):
    return as_json({"compilerOptions": {"paths": {"@/*": [f"./{folder}/*"]}}})


def churn():
    files = {"src/a.ts": 'import "./helper";\n', "src/helper.ts": SOURCE, "src/z.ts": 'import "./helper";\n'}
    for start in range(0, 512, 128):
        files[f"src/block-{start:03d}.ts"] = "".join(f'import "@sample/resource-{index:03d}";\n'
                                                      for index in range(start, start + 128))
    return files


FIXTURES = {
    "repeated": {**{f"src/page-{index}.ts": IMPORTS for index in range(16)},
                 "src/helper.ts": SOURCE, "lib/shared.ts": SOURCE, "tsconfig.json": aliases("lib")},
    "scopes": {
        "left/deep/a.ts": IMPORTS, "left/deep/b.ts": IMPORTS, "left/deep/helper.ts": SOURCE,
        "left/lib/shared.ts": SOURCE, "left/tsconfig.json": aliases("lib"),
        "right/deep/a.ts": IMPORTS, "right/deep/b.ts": IMPORTS, "right/deep/helper.ts": SOURCE,
        "right/lib/shared.ts": SOURCE, "right/tsconfig.json": aliases("lib"),
    },
    "refresh": {"src/a.ts": 'import "@/shared";\n', "src/b.ts": 'import "@/shared";\n',
                "first/shared.ts": SOURCE, "second/shared.ts": SOURCE, "tsconfig.json": aliases("first")},
    "python": {"pkg/a.py": "from .shared import method\n", "pkg/b.py": "from .shared import method\n",
               "pkg/shared.py": "def method():\n    return 1\n"},
    "unique": {"src/main.ts": "".join(f'import "@sample/entry{index}";\n' for index in range(48))},
    "cap": churn(),
}


def scan(folder, *, brief=None):
    with patch.object(discovery, "resolve_import", wraps=discovery.resolve_import) as calls, patch.object(
        discovery, "resolve_python_import", wraps=discovery.resolve_python_import
    ) as python_calls, patch.object(discovery, "read_source", wraps=discovery.read_source) as reads:
        report = discovery.scan(folder, brief=brief)
    edges = report.get("graph", {}).get("edges", [])
    links = [edge for edge in edges if edge["relationship"] == "imports"]
    return dict(report=sha256(as_json(report).encode()).hexdigest(), sources=reads.call_count,
                calls=calls.call_count, python_calls=python_calls.call_count, links=len(links),
                targets=sorted({edge["target"] for edge in links}), truncated=report["truncated"])


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        result = {}
        for name in contract["scenarios"]:
            folder = root / name
            for relative, source in FIXTURES[name].items():
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
            first = scan(folder)
            if name == "refresh":
                (folder / "tsconfig.json").write_text(aliases("second"), encoding="utf-8")
                result[name] = [first, scan(folder)]
            else:
                result[name] = [first, scan(folder, brief=1)]
        return result


def compare(rows, reference, contract):
    invariant = ("report", "sources", "python_calls", "links", "targets", "truncated")
    for name, target in contract["cases"].items():
        expected_rows = zip(reference[name], rows[name], target, strict=True)
        for before, after, guide in expected_rows:
            if (before["calls"] != guide["before"] or after["calls"] != guide["after"]
                    or after["links"] != guide.get("links", 0) or after["targets"] != guide.get("targets", [])
                    or after["python_calls"] != guide.get("python_calls", 0) or after["truncated"]
                    or any(after[key] != before[key] for key in invariant)):
                return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
