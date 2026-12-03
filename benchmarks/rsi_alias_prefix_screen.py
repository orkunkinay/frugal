"""Check a bounded alias prefix screen against unchanged graph reports."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_import_resolution_reuse import SOURCE, churn, scan
from engine.data import as_json

SUITE = "bounded-alias-prefix-screen"
PROTOCOL = "rsi/alias-prefix-screen-protocol-v1.json"
HARNESS = "benchmarks/rsi_alias_prefix_screen.py"
REUSE = "benchmarks/rsi_import_resolution_reuse.py"


def config(paths):
    return as_json({"compilerOptions": {"paths": paths}})


FIXTURES = {
    "external": {"src/main.ts": 'import "pg";\nimport "@supabase/supabase-js";\nimport "unknown";\n'},
    "prefix": {
        "src/main.ts": 'import "./helper";\nimport "@/data";\nimport "@other/cache";\nimport "pg";\n',
        "src/helper.ts": SOURCE, "lib/data.ts": SOURCE, "tsconfig.json": config({"@/*": ["lib/*"]}),
    },
    "exact": {
        "src/main.ts": 'import "client";\nimport "client-tests";\nimport "logger";\n',
        "lib/client.ts": SOURCE, "tsconfig.json": config({"client": ["lib/client"]}),
    },
    "leading-star": {
        "src/main.ts": 'import "@private/asset";\nimport "unknown";\n',
        "lib/@private.ts": SOURCE, "tsconfig.json": config({"*/asset": ["lib/*"]}),
    },
    "too-many-prefixes": {
        "src/main.ts": 'import "q34/item";\nimport "unknown";\n',
        "lib/item.ts": SOURCE, "tsconfig.json": config({f"q{i}/*": ["lib/*"] for i in range(35)}),
    },
    "nested-scopes": {
        "main.ts": 'import "@/item";\nimport "workspace/item";\n',
        "child/main.ts": 'import "@/item";\nimport "workspace/item";\n',
        "root/item.ts": SOURCE, "child/lib/item.ts": SOURCE,
        "tsconfig.json": config({"@/*": ["root/*"]}),
        "child/tsconfig.json": config({"workspace/*": ["lib/*"]}),
    },
    "python": {"pkg/a.py": "from .helper import value\nimport pg\n", "pkg/helper.py": "value = 1\n"},
    "cache-churn": churn(),
}


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        rows = {}
        for name in contract["scenarios"]:
            folder = root / name
            for relative, source in FIXTURES[name].items():
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
            rows[name] = [scan(folder), scan(folder, brief=1)]
    return rows


def compare(rows, reference, contract):
    for name, target in contract["expected"].items():
        before, after = reference[name][0], rows[name][0]
        if not (before["calls"] == target["before"] and after["calls"] == target["after"]
                and after["targets"] == target.get("targets", [])
                and all(after[key] == before[key] for key in before if key != "calls")
                and rows[name][1] == reference[name][1]):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(REUSE,))
