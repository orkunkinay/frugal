"""Resolve flat Node condition maps only when the target is invariant."""

import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_node_package_imports import CODE, ENTRY
from benchmarks.rsi_node_provider_aliases import scan

SUITE = "node-invariant-import-conditions"
PROTOCOL = "rsi/node-invariant-conditions-protocol-v1.json"
HARNESS = "benchmarks/rsi_node_invariant_conditions.py"
LOCAL = "./lib/cost.mjs"
OTHER = "./lib/other.mjs"
STUB = "node_modules/openai/index.mjs"
FIXTURES = {
    "default-only": ("#cost", {"default": LOCAL}),
    "same-target": ("#cost", {"node": LOCAL, "optional": LOCAL, "default": LOCAL}),
    "default-first": ("#cost", {"default": LOCAL, "node": OTHER}),
    "diverging": ("#cost", {"optional": OTHER, "default": LOCAL}),
    "nested": ("#cost", {"node": {"default": LOCAL}, "default": LOCAL}),
    "blocked": ("#cost", {"optional": None, "default": LOCAL}),
    "no-default": ("#cost", {"optional": LOCAL}),
    "integer-key": ("#cost", {"default": LOCAL, "0": LOCAL}),
    "wildcard": ("#*", {"optional": "./lib/*.mjs", "default": "./lib/*.mjs"}),
    "provider": ("#cost", {"optional": "openai", "default": "openai"}),
    "diverging-providers": ("#cost", {"optional": "@upstash/redis", "default": "openai"}),
}


def runtime(folder, conditional):
    code = """
import { fileURLToPath } from "node:url";
try { process.stdout.write(fileURLToPath(import.meta.resolve("#cost"))); }
catch (error) { process.stdout.write(error.code); }
"""
    environment = {key: value for key, value in os.environ.items() if key not in {"NODE_OPTIONS", "NODE_PATH"}}
    flags = ["--conditions=optional"] if conditional else []
    result = subprocess.check_output(["node", *flags, "--input-type=module", "-e", code], cwd=folder / Path(ENTRY).parent,
                                     timeout=10, text=True, env=environment)
    return Path(result).relative_to(folder).as_posix() if Path(result).is_absolute() else result


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        result = {}
        for name in contract["scenarios"]:
            folder = root / name
            alias, values = FIXTURES[name]
            files = {ENTRY: 'import "#cost";', "package.json": json.dumps({"imports": {alias: values}}),
                     "lib/cost.mjs": CODE, "lib/other.mjs": CODE}
            for package in ("openai", "@upstash/redis"):
                files["node_modules/" + package + "/package.json"] = json.dumps({"name": package, "exports": "./index.mjs"})
                files["node_modules/" + package + "/index.mjs"] = "export default null;"
            for relative, source in files.items():
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
            result[name] = dict(scan(folder), runtime=[runtime(folder, False), runtime(folder, True)])
        return result


def compare(rows, reference, contract):
    for name, expected in contract["expected"].items():
        row, prior = rows[name], reference[name]
        if (any(row[key] != before for key, before in expected.items())
                or any(row[key] != prior[key] for key in ("runtime", "brief", "reads", "private"))
                or prior["via"] or row["services"] != (["ai-api"] if row["via"] else [])):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__,
        inputs=("benchmarks/rsi_node_provider_aliases.py", "benchmarks/rsi_node_package_imports.py",
                "benchmarks/rsi_node_import_patterns.py"))
