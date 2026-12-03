"""Find direct external awaits under a Durable Object request gate."""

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

SUITE = "durable-object-external-gate-signal"
PROTOCOL = "rsi/durable-external-gate-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_external_gate.py"
TRACE = "benchmarks/durable_local/routing_fixture.mjs"
RULE = "durable-object-external-gate"
PRIVATE = "PRIVATE_TEST_SOURCE_VALUE"
HEADER = 'import { DurableObject } from "cloudflare:workers";\n'
AWAIT = f'const reply = await fetch("{PRIVATE}");'
GATE = f"return this.ctx.blockConcurrencyWhile(async () => {{ {AWAIT} }});"


def fixture(body, *, header=HEADER, method="async fetch(request)", base="DurableObject"):
    return header + f"export class Unit extends {base} {{\n  {method} {{\n    {body}\n  }}\n}}"


FIXTURES = {
    "real": (ROOT / TRACE).read_text(encoding="utf-8"),
    "direct": fixture(GATE),
    "typed-alias": fixture(GATE.replace(f'fetch("{PRIVATE}")', f'globalThis.fetch("{PRIVATE}")'),
                           header='import { DurableObject as Base } from "cloudflare:workers";\n',
                           method="async fetch(request: Request): Promise<Response>", base="Base<Env>"),
    "multiple": fixture(GATE.replace("return", "await", 1) + "\n    " + GATE),
    "unrelated-timer": fixture(GATE + "\n    setInterval(() => fetch('/poll'), 1000);"),
    "no-module": fixture(GATE, header=""),
    "other-base": fixture(GATE, base="Unrelated"),
    "ordinary": fixture(AWAIT),
    "storage": fixture(GATE.replace(f'fetch("{PRIVATE}")', 'this.ctx.storage.get("draft")')),
    "constructor": fixture(GATE, method="constructor(ctx, env)"),
    "static": fixture(GATE, method="static async fetch(request)"),
    "nested-gate": fixture(f"const never = () => {{ {GATE} }};"),
    "nested-call": fixture(GATE.replace(AWAIT, f"const never = async () => {{ {AWAIT} }};")),
    "comment": fixture(f"/* {GATE} */ return new Response(null);"),
    "string": fixture("const data = `" + GATE + "`;"),
    "different-receiver": fixture(GATE.replace("this.ctx", "something.else")),
    "shadowed-global": fixture(GATE, header=HEADER + "const fetch = async () => null;\n"),
    "shadowed-argument": fixture(GATE, method="async fetch(fetch)"),
    "constructor-metadata": fixture(GATE.replace(f'fetch("{PRIVATE}")', 'this.ctx.storage.deleteAlarm()')),
}


def compact_base(report, brief):
    operations = {node["id"] for node in report["graph"]["nodes"] if node["kind"] == "operation"
                  and node["id"].endswith(":" + RULE)}
    changed_files = {edge["source"] for edge in report["graph"]["edges"] if edge["target"] in operations}
    report["graph"]["edges"] = [edge for edge in report["graph"]["edges"] if edge["target"] not in operations]
    referenced = {edge[part] for edge in report["graph"]["edges"] for part in ("source", "target")}
    report["graph"]["nodes"] = [node for node in report["graph"]["nodes"]
                                if node["id"] not in operations and (node["id"] not in changed_files or node["id"] in referenced)]
    for result in (report, brief):
        result["findings"] = [row for row in result["findings"] if row["rule"] != RULE]
    brief["finding_count"] = len(brief["findings"])
    return sha256(as_json([report, brief]).encode()).hexdigest()


def scan(folder, text):
    (folder / "worker.ts").write_text(text, encoding="utf-8")
    with patch.object(discovery, "read_source", wraps=discovery.read_source) as reads:
        full, brief = discovery.scan(folder), discovery.scan(folder, brief=20)
    matches = [[row["line"] for row in report["findings"] if row["rule"] == RULE] for report in (full, brief)]
    clean = PRIVATE not in as_json([full, brief])
    knowledge = dict(version=1, entries={"gate": dict(lesson="review", status="validated", tags=["durable-objects"],
                                                      requires_evidence_topics=["durable-objects"])})
    pulled = [bool(retrieve_from_scan(knowledge, report, (), 1)["lessons"]) for report in (full, brief)]
    return dict(matches=matches, clean=clean, learned=pulled, before=compact_base(full, brief), reads=reads.call_count)


def measure(contract):
    with TemporaryDirectory() as directory:
        folder = Path(directory).resolve()
        return {name: scan(folder, FIXTURES[name]) for name in contract["scenarios"]}


def compare(rows, reference, contract):
    for name, lines in contract["lines"].items():
        row, before = rows[name], reference[name]
        if not (row["matches"] == [lines, lines] and before["matches"] == [[], []]
                and row["learned"] == [bool(lines), bool(lines)] and row["clean"] is True
                and row["before"] == before["before"] and row["reads"] == before["reads"] == 2):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(TRACE,))
