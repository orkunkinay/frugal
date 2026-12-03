"""Compare exact local package import maps with Node's resolver."""

from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json
from engine.trace import trace

SUITE = "node-exact-local-package-imports"
PROTOCOL = "rsi/node-package-imports-protocol-v1.json"
HARNESS = "benchmarks/rsi_node_package_imports.py"
ENTRY = "app/api/cost/route.mjs"
CODE = 'import OpenAI from "openai";\nexport default OpenAI;'
HELPER = "lib/cost.mjs"
INNER = "app/lib/inner.mjs"
TYPESCRIPT = "lib/typed.ts"


def manifest(target, alias="#cost"):
    return as_json({"imports": {alias: target}})


FIXTURES = {
    "exact": {"package.json": manifest("./lib/cost.mjs")},
    "nearest": {"package.json": manifest("./lib/cost.mjs"), "app/package.json": manifest("./lib/inner.mjs"),
                INNER: CODE},
    "blocked": {"package.json": manifest("./lib/cost.mjs"), "app/package.json": "{}"},
    "symlink": {"package.json": manifest("./lib/cost.mjs"), "actual.json": "{}"},
    "outside": {"package.json": manifest("../cost.mjs")},
    "nodes-dir": {"package.json": manifest("./lib/node_modules/cost.mjs")},
    "conditional": {"package.json": manifest({"default": "./lib/cost.mjs"})},
    "external": {"package.json": manifest("openai")},
    "wildcard": {"package.json": manifest("./lib/*.mjs", "#*")},
    "typescript": {"package.json": manifest("./lib/cost.mjs"),
                   "tsconfig.json": as_json({"compilerOptions": {"paths": {"#cost": ["lib/typed.ts"]}}}),
                   TYPESCRIPT: CODE},
    "focused": {"package.json": manifest("./lib/cost.mjs"), "app/package.json": "{}"},
    "capped": {"package.json": manifest("./lib/cost.mjs")},
}


def node_target(folder):
    code = """
import { fileURLToPath } from "node:url";
try { process.stdout.write(fileURLToPath(import.meta.resolve("#cost"))); }
catch (error) { process.stdout.write(error.code); }
"""
    environment = {key: value for key, value in os.environ.items() if key not in {"NODE_OPTIONS", "NODE_PATH"}}
    result = subprocess.check_output(["node", "--input-type=module", "-e", code], cwd=folder / Path(ENTRY).parent,
                                     timeout=10, text=True, env=environment)
    return Path(result).relative_to(folder).as_posix() if Path(result).is_absolute() else result


def scan(folder, name):
    changed = {ENTRY, HELPER, "package.json"}
    focus = name == "focused"
    with patch.object(discovery, "read_source", wraps=discovery.read_source) as reads, patch.object(
        discovery, "changed_paths", return_value=changed
    ), patch.object(discovery, "MAX_SCAN_BYTES", 25 if name == "capped" else discovery.MAX_SCAN_BYTES):
        result = discovery.scan(folder, "fixture" if focus else None, focus=focus)
    reached = trace(result, ENTRY)
    imports = [edge["target"].removeprefix("file:") for edge in result["graph"]["edges"] if edge["relationship"] == "imports"]
    result["graph"]["edges"] = [edge for edge in result["graph"]["edges"] if edge["relationship"] != "imports"]
    return dict(imports=imports, providers=sorted(reached["services"]), reads=reads.call_count,
                report=sha256(as_json(result).encode()).hexdigest(), runtime=node_target(folder),
                truncated=result["truncated"])


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        rows = {}
        for name in contract["scenarios"]:
            folder = root / name
            files = {**FIXTURES[name], ENTRY: 'import "#cost";', HELPER: CODE}
            for relative, source in files.items():
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
            if name == "symlink":
                (folder / "app/package.json").symlink_to(folder / "actual.json")
            rows[name] = scan(folder, name)
        return rows


def compare(rows, reference, contract):
    for name, row in rows.items():
        expected, prior = contract["expected"][name], reference[name]
        if (not all(row[key] == value for key, value in expected.items())
                or row["providers"] != (["ai-api"] if row["imports"] else [])
                or any(row[key] != prior[key] for key in ("report", "reads", "runtime", "truncated"))
                or prior["imports"] != ([TYPESCRIPT] if name == "typescript" else [])):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
