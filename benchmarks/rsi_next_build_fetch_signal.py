"""Check narrow static evidence of HTTP fetches in route parameter generation."""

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
from scripts.rsi import retrieve_from_scan

SUITE = "next-static-build-fetch-evidence"
PROTOCOL = "rsi/next-build-fetch-protocol-v1.json"
HARNESS = "benchmarks/rsi_next_build_fetch_signal.py"
RULE = "static-build-fetch"
PRIVATE = "private-title-fixture"
URL = f"'https://local.invalid/{PRIVATE}'"
APP = "app/collections/[group]/[item]/page.js"
DEFAULT = f"export async function generateStaticParams() {{\n  const result = await fetch({URL});\n  return result.json();\n}}"
KNOWLEDGE = dict(version=1, entries={"catalog": dict(lesson="fixture", status="validated",
                 tags=["next-build-catalog"], requires_evidence_topics=["next-build-catalog"])})

FIXTURES = {
    "body-fetch": (APP, DEFAULT),
    "route-handler": ("src/app/events/[slug]/route.ts", f"export function generateStaticParams() {{ return fetch({URL}); }}"),
    "parent-layout": ("app/catalog/[group]/layout.tsx", (
        "export async function generateStaticParams({params}: Props): Promise<Entry[]> {\n"
        "  return await globalThis.fetch(`https://local.invalid/private-title-fixture/${params.group}`);\n}"
    )),
    "two-statements": (APP, f"export async function generateStaticParams() {{\n await fetch({URL});\n return fetch({URL});\n}}"),
    "catch-all": ("workspace/src/app/articles/[[...parts]]/page.tsx", DEFAULT),
    "static-filename": ("app/catalog/page.js", DEFAULT),
    "outside-app": ("src/event/[slug]/page.js", DEFAULT),
    "ordinary-function": (APP, DEFAULT.replace("generateStaticParams", "renderData")),
    "regular-page-fetch": (APP, f"export function generateStaticParams() {{return [{{item:'one'}}];}}\n"
                                  f"export default async function Page() {{return await fetch({URL});}}"),
    "non-network": (APP, DEFAULT.replace(URL, "'data:text/plain,fixture'")),
    "url-not-literal": (APP, DEFAULT.replace(URL, "process.env.CATALOG_URL")),
    "nested-unused": (APP, f"export function generateStaticParams() {{\n  const later = async () => {{return fetch({URL});}};\n  return [];\n}}"),
    "local-parameter": (APP, DEFAULT.replace("generateStaticParams()", "generateStaticParams(fetch)")),
    "local-declaration": (APP, f"const fetch = async () => [];\n{DEFAULT}"),
    "named-import": (APP, f'import {{ cachedFetch as fetch }} from "./data.js";\n{DEFAULT}'),
    "mixed-named-import": (APP, f'import base, {{ cachedFetch as fetch }} from "./data.js";\n{DEFAULT}'),
    "destructured-local": (APP, f"const [fetch] = local;\n{DEFAULT}"),
    "global-override": (APP, f"globalThis.fetch = fixture;\n{DEFAULT}"),
    "string": (APP, f"const example = {as_json(DEFAULT, compact=True)};"),
    "comment": (APP, f"/* {DEFAULT} */"),
    "incomplete": (APP, DEFAULT[:-1]),
    "indirect-helper": (APP, DEFAULT.replace(f"fetch({URL})", "buildCatalog()")),
    "oversized-body": (APP, DEFAULT[:-1] + "\nconst filler = 'x';\n" * 1800 + "}"),
    "existing-finding": (APP, DEFAULT + '\nsetInterval(() => fetch("/private-title-fixture"), 1000);'),
}


def inspect(root, name):
    relative, text = FIXTURES[name]
    file = root / relative
    file.parent.mkdir(parents=True)
    file.write_text(text, encoding="utf-8")
    with patch.object(discovery, "read_source", wraps=discovery.read_source) as read:
        report, brief = discovery.scan(root), discovery.scan(root, brief=8)
        reads = read.call_count
    private = PRIVATE in as_json([report, brief])
    selected = [bool(retrieve_from_scan(KNOWLEDGE, item, (), 3)["lessons"]) for item in (report, brief)]
    lines = [item["line"] for item in report["findings"] if item["rule"] == RULE]
    brief_lines = [item["line"] for item in brief["findings"] if item["rule"] == RULE]
    for item in (report, brief):
        item["findings"] = [finding for finding in item["findings"] if finding["rule"] != RULE]
    brief["finding_count"] -= len(brief_lines)
    graph = report["graph"]
    nodes = {item["id"] for item in graph["nodes"] if item["id"].endswith(":" + RULE)}
    edges = [item for item in graph["edges"] if item["target"] in nodes]
    graph["nodes"] = [item for item in graph["nodes"] if item["id"] not in nodes]
    graph["edges"] = [item for item in graph["edges"] if item not in edges]
    if edges and not any(f"file:{relative}" in (edge["source"], edge["target"]) for edge in graph["edges"]):
        graph["nodes"] = [item for item in graph["nodes"] if item["id"] != f"file:{relative}"]
    expected = [dict(source="file:" + relative, target=f"operation:{relative}:{line}:{RULE}", relationship="contains-signal")
                for line in lines]
    return dict(lines=lines, brief_lines=brief_lines, reads=reads, private=private, selected=selected,
                graph=edges == expected, other=sha256(as_json([report, brief]).encode()).hexdigest())


def measure(contract):
    with TemporaryDirectory() as folder:
        parent = Path(folder).resolve()
        return {name: inspect(parent / name, name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(not baseline[name]["lines"] and row["lines"] == row["brief_lines"] == contract["lines"].get(name, [])
               and row["reads"] == baseline[name]["reads"] == 2 and row["graph"] and not row["private"]
               and row["selected"] == [bool(row["lines"])] * 2 and row["other"] == baseline[name]["other"]
               for name, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
