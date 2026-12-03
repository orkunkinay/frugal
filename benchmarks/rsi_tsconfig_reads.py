"""Compare project alias discovery with a single read per config."""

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

SUITE = "single-read-project-aliases"
PROTOCOL = "rsi/tsconfig-reads-protocol-v1.json"
HARNESS = "benchmarks/rsi_tsconfig_reads.py"
ALIASES = '{"compilerOptions":{"paths":{"@/*":["./lib/*"]}}}'
IMPORT = 'import "@/feature";\n'
SOURCE = "export const x = 1;\n"
FIXTURES = {
    "ordinary": {"app/page.ts": IMPORT, "lib/feature.ts": SOURCE, "tsconfig.json": ALIASES},
    "scopes": {
        "app/page.ts": IMPORT, "lib/feature.ts": SOURCE, "nested/app/page.ts": IMPORT,
        "nested/lib/feature.ts": SOURCE, "nested/tsconfig.json": ALIASES, "tsconfig.json": ALIASES,
        "workers/tsconfig.json": "{}",
    },
    "unreadable": {
        "app/page.ts": IMPORT, "lib/feature.ts": SOURCE, "tsconfig.json": ALIASES,
        "invalid/tsconfig.json": "{", "binary/tsconfig.json": b"\x00",
        "encoding/tsconfig.json": b"\xff", "oversize/tsconfig.json": b" " * (256 * 1024 + 1),
    },
    "after-limit": {"app/page.ts": IMPORT, "lib/feature.ts": SOURCE, "tsconfig.json": ALIASES},
    "config-at-limit": {"a/tsconfig.json": '{"title":"é"}', "z.ts": SOURCE},
    "no-config": {"app/page.ts": IMPORT, "lib/feature.ts": SOURCE},
    "monorepo": {
        f"project-{index:02d}/tsconfig.json": "/*" + "x" * 8192 + "*/" + ALIASES
        for index in range(24)
    },
}


def scan(folder, *, brief=None, focus=False, cap=None):
    original = discovery.read_source
    calls = []

    def read(path):
        source = original(path)
        calls.append([path.relative_to(folder).as_posix(), None if source is None else len(source.encode("utf-8"))])
        return source

    changed = {"app/page.ts", "lib/feature.ts", "nested/app/page.ts", "nested/lib/feature.ts", "nested/tsconfig.json"}
    with patch.object(discovery, "read_source", side_effect=read), patch.object(
        discovery, "changed_paths", return_value=changed
    ), patch.object(discovery, "MAX_SCAN_BYTES", cap or discovery.MAX_SCAN_BYTES):
        report = discovery.scan(folder, "fixture" if focus else None, focus=focus, brief=brief)
    edges = report.get("graph", {}).get("edges", [])
    return dict(report=sha256(as_json(report).encode()).hexdigest(), reads=calls,
                imports=[[row["source"], row["target"]] for row in edges if row["relationship"] == "imports"],
                entrypoint="entry:workers/tsconfig.json" in {row["id"] for row in report.get("graph", {}).get("nodes", [])},
                truncated=report["truncated"])


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        reports = {}
        for name in contract["scenarios"]:
            folder = root / name
            for relative, source in FIXTURES[name].items():
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(source if isinstance(source, bytes) else source.encode("utf-8"))
            if name == "unreadable":
                (folder / "redirect").mkdir()
                (folder / "redirect" / "tsconfig.json").symlink_to(folder / "tsconfig.json")
            target = contract["cases"][name]
            reports[name] = {mode: scan(folder, brief=1 if mode == "brief" else None,
                                        focus=mode == "focus", cap=target.get("cap")) for mode in target["modes"]}
    return reports


def compare(rows, reference, contract):
    for name, target in contract["cases"].items():
        for mode, expected in target["modes"].items():
            before, after = reference[name][mode], rows[name][mode]
            visited = set()
            reduced = []
            for path, size in before["reads"]:
                if path not in visited:
                    reduced.append([path, size])
                    visited.add(path)
            if (after["reads"] != reduced or len(before["reads"]) - len(reduced) != expected["saved"]
                    or before["report"] != after["report"] or after["truncated"] != expected.get("truncated", False)
                    or after["imports"] != expected.get("imports", [])
                    or after["entrypoint"] != expected.get("entrypoint", False)):
                return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
