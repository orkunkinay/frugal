"""Verify dependency tracing through configured hash-prefixed TypeScript paths."""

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
from engine.trace import impact, trace

SUITE = "hash-prefixed-typescript-aliases"
PROTOCOL = "rsi/hash-path-alias-protocol-v1.json"
HARNESS = "benchmarks/rsi_hash_path_alias.py"
ENTRY = "app/api/cost/route.ts"
HELPER = "lib/cost.ts"
IMPLEMENTATION = 'import OpenAI from "openai";\nconst client = new OpenAI(); client.responses.create({});'


def config(alias):
    return as_json({"compilerOptions": {"paths": {alias: ["./lib/cost"]}}})


FIXTURES = {
    "named": {ENTRY: 'import { work } from "#cost";', "tsconfig.json": config("#cost")},
    "wildcard": {ENTRY: 'import "#app/cost";', "tsconfig.json": config("#app/*")},
    "slash": {ENTRY: 'const helper = require("#/cost");', "tsconfig.json": config("#/*")},
    "dynamic": {ENTRY: 'const load = () => import("#cost");', "tsconfig.json": config("#cost")},
    "masked": {ENTRY: '// import "#cost";\nconst text = `import "#cost";`;', "tsconfig.json": config("#cost")},
    "unconfigured": {ENTRY: 'import "#cost";', "package.json": as_json({"imports": {"#cost": "./lib/cost.ts"}})},
    "malformed": {ENTRY: 'import "#"\nimport "#cost#extra";\nimport "normal#cost";',
                  "tsconfig.json": config("#cost")},
    "nearest-scope": {ENTRY: 'import "#cost";', "tsconfig.json": config("#cost"),
                      "app/tsconfig.json": config("#other")},
    "relative": {ENTRY: 'import "../../../lib/cost";'},
}


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        rows = {}
        for name in contract["scenarios"]:
            folder = root / name
            for path, value in dict(FIXTURES[name], **{HELPER: IMPLEMENTATION}).items():
                target = folder / path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(value, encoding="utf-8")
            with patch.object(discovery, "read_source", wraps=discovery.read_source) as calls:
                report = discovery.scan(folder)
            reach = trace(report, ENTRY)
            changes = impact(dict(report, changed_paths=[HELPER]))
            edges = report["graph"]["edges"]
            imports = [[edge["source"], edge["target"]] for edge in edges if edge["relationship"] == "imports"]
            report["graph"]["edges"] = [edge for edge in edges if edge["relationship"] != "imports"]
            rows[name] = dict(imports=imports, providers=sorted(reach["services"]), findings=[row["rule"] for row in reach["findings"]],
                              affected=[row["path"] for row in changes["entrypoints"]], reads=calls.call_count,
                              unchanged=sha256(as_json(report).encode()).hexdigest())
        return rows


def compare(rows, reference, contract):
    for name, row in rows.items():
        expected = contract["linked"] if name in contract["paths"] else contract["unlinked"]
        before = reference[name]
        if (any(row[key] != value for key, value in expected.items())
                or any(row[key] != before[key] for key in ("reads", "unchanged"))):
            return False
        if name != "relative" and any(before[key] for key in contract["unlinked"]):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
