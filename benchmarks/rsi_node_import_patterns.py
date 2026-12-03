"""Check safe wildcard package mappings against Node's local resolver."""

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
from benchmarks.rsi_node_package_imports import CODE, ENTRY
from engine import discovery
from engine.data import as_json

SUITE = "node-local-package-import-patterns"
PROTOCOL = "rsi/node-import-patterns-protocol-v1.json"
HARNESS = "benchmarks/rsi_node_import_patterns.py"
EXACT = "lib/cost.mjs"
SPECIFIC = "chosen/cost.mjs"
BROAD = "wide/cost.mjs"
WIDE = {"#*": "./wide/*.mjs"}
FEATURE = {"#feature/*": "./wide/*.mjs"}
FIXTURES = {
    "simple": ("#cost", {"#*": "./lib/*.mjs"}, [EXACT]),
    "long-prefix": ("#feature/cost", {**WIDE, "#feature/*": "./chosen/*.mjs"}, [SPECIFIC, "wide/feature/cost.mjs"]),
    "long-suffix": ("#feature/cost.mjs", {**FEATURE, "#feature/*.mjs": "./chosen/*.mjs"},
                    [SPECIFIC, "wide/cost.mjs.mjs"]),
    "nested-capture": ("#feature/alpha/cost", {"#feature/*": "./chosen/*.mjs"}, ["chosen/alpha/cost.mjs"]),
    "replace-twice": ("#widget/cost", {"#widget/*": "./chosen/*/copy-*.mjs"}, ["chosen/cost/copy-cost.mjs"]),
    "empty-capture": ("#feature", {"#feature*": "./wide/cost*.mjs"}, [BROAD]),
    "blocked-exact": ("#cost", {**WIDE, "#cost": None}, [BROAD]),
    "conditional-exact": ("#cost", {**WIDE, "#cost": {"default": "./chosen/cost.mjs"}}, [BROAD, SPECIFIC]),
    "conditional-pattern": ("#feature/cost", {**WIDE, "#feature/*": {"default": "./chosen/*.mjs"}},
                            [SPECIFIC, "wide/feature/cost.mjs"]),
    "unsafe-capture": ("#feature/../cost", {"#feature/*": "./wide/*.mjs"}, ["cost.mjs"]),
    "trailing-slash": ("#cost/", {"#cost/": "./lib/cost.mjs"}, [EXACT]),
    "exact": ("#cost", {**WIDE, "#cost": "./lib/cost.mjs"}, [EXACT, BROAD]),
    "partial-map": ("#cost", {**WIDE, **{f"#a{index}": None for index in range(255)}, "#cost": "./lib/cost.mjs"},
                    [EXACT, BROAD]),
}


def node_target(root, specifier):
    script = """
import { fileURLToPath } from "node:url";
try { process.stdout.write(fileURLToPath(import.meta.resolve(process.argv[1]))); }
catch (error) { process.stdout.write(error.code); }
"""
    environment = {key: value for key, value in os.environ.items() if key not in {"NODE_OPTIONS", "NODE_PATH"}}
    value = subprocess.check_output(["node", "--input-type=module", "-e", script, specifier],
                                    cwd=root / Path(ENTRY).parent, timeout=10, text=True, env=environment)
    return Path(value).relative_to(root).as_posix() if Path(value).is_absolute() else value


def measure(contract):
    with TemporaryDirectory() as directory:
        base = Path(directory).resolve()
        rows = {}
        for name in contract["scenarios"]:
            root = base / name
            specifier, mapping, targets = FIXTURES[name]
            files = {ENTRY: f'import "{specifier}";', "package.json": as_json({"imports": mapping})}
            files.update(dict.fromkeys(targets, CODE))
            for file, source in files.items():
                path = root / file
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
            with patch.object(discovery, "read_source", wraps=discovery.read_source) as reads:
                report = discovery.scan(root)
            graph = report["graph"]
            imports = [edge["target"].removeprefix("file:") for edge in graph["edges"] if edge["relationship"] == "imports"]
            graph["edges"] = [edge for edge in graph["edges"] if edge["relationship"] != "imports"]
            rows[name] = dict(imports=imports, runtime=node_target(root, specifier), reads=reads.call_count,
                              unchanged=sha256(as_json(report).encode()).hexdigest(), truncated=report["truncated"])
        return rows


def compare(rows, reference, contract):
    for name, row in rows.items():
        prior, expected = reference[name], contract["expected"][name]
        if (any(row.get(key) != value for key, value in expected.items())
                or any(row[key] != prior[key] for key in ("runtime", "reads", "unchanged", "truncated"))
                or prior["imports"] != (["lib/cost.mjs"] if name in {"trailing-slash", "exact"} else [])):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__,
        inputs=("benchmarks/rsi_node_package_imports.py",))
