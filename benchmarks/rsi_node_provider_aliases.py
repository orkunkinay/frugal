"""Verify source-scoped provider signals from local Node package aliases."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_node_import_patterns import node_target
from benchmarks.rsi_node_package_imports import CODE, ENTRY
from engine import discovery
from engine.data import as_json
from engine.trace import trace

SUITE = "node-provider-package-aliases"
PROTOCOL = "rsi/node-provider-aliases-protocol-v1.json"
HARNESS = "benchmarks/rsi_node_provider_aliases.py"
PRIVATE = "PRIVATE_SOURCE_SPECIFIER"
FIXTURES = {
    "ai-exact": (f"#{PRIVATE}", {f"#{PRIVATE}": "openai"}, "openai"),
    "redis-exact": ("#cache", {"#cache": "@upstash/redis"}, "@upstash/redis"),
    "host-wildcard": ("#platform/analytics", {"#platform/*": "@vercel/*"}, "@vercel/analytics"),
    "local-target": ("#local", {"#local": "./lib/cost.mjs"}, None),
    "unknown-package": ("#local", {"#local": "unrecognized-package"}, "unrecognized-package"),
    "scope-boundary": ("#cache", {"#cache": "@upstash/redis"}, "@upstash/redis"),
    "conditional": ("#cache", {"#cache": {"default": "@upstash/redis"}}, "@upstash/redis"),
    "blocked": ("#cache", {"#*": "@upstash/*", "#cache": None}, None),
    "builtin": ("#local", {"#local": "node:fs"}, None),
}


def scan(folder):
    with patch.object(discovery, "read_source", wraps=discovery.read_source) as calls:
        full, brief = discovery.scan(folder), discovery.scan(folder, brief=5)
    signal = full["providers"]
    chosen = {provider: [row["line"] for row in rows if row["kind"] == "package-import"]
              for provider, rows in signal.items()}
    result = trace(full, ENTRY)
    brief_hash = sha256(as_json(brief).encode()).hexdigest()
    return dict(services=sorted(result["services"]),
                via={kind: record["via"] for kind, record in result["services"].items()},
                alias_signals={provider: lines for provider, lines in chosen.items() if lines},
                brief=brief_hash, reads=calls.call_count, private=PRIVATE in as_json(full))


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        rows = {}
        for case in contract["scenarios"]:
            folder = root / case
            specifier, imports, install = FIXTURES[case]
            files = {ENTRY: f'import "{specifier}";', "package.json": as_json({"imports": imports})}
            if install:
                folder_name = "node_modules/" + install
                files[folder_name + "/package.json"] = as_json({"name": install, "exports": "./index.mjs"})
                files[folder_name + "/index.mjs"] = "export default null;"
            if case == "scope-boundary":
                files["app/package.json"] = "{}"
            if case == "local-target":
                files["lib/cost.mjs"] = CODE
            for relative, source in files.items():
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(source, encoding="utf-8")
            details = scan(folder)
            if case != "builtin":
                details["runtime"] = node_target(folder, specifier)
            rows[case] = details
        return rows


def compare(rows, reference, contract):
    for name, row in rows.items():
        prior, expected = reference[name], contract["expected"][name]
        if (any(row[key] != value for key, value in expected.items()) or row["private"]
                or any(row[key] != prior[key] for key in ("brief", "reads", "private"))
                or row.get("runtime") != prior.get("runtime") or prior["alias_signals"]):
            return False
        if name in contract["added"]:
            service = row["services"][0]
            if prior["services"] or row["via"] != {service: [ENTRY]} or row["alias_signals"] != {service: [1]}:
                return False
        elif row != prior:
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__,
        inputs=("benchmarks/rsi_node_import_patterns.py", "benchmarks/rsi_node_package_imports.py"))
