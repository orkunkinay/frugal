"""Distinguish unambiguous bodyless Supabase queries from wide responses."""

import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.rsi_supabase_default_select import CREATE, FROM, digest
from engine.discovery import scan

SUITE = "supabase-head-projection-parity"
PROTOCOL = "rsi/supabase-head-projection-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_head_projection.py"
INPUTS = ("benchmarks/rsi_supabase_default_select.py",)


def select(options):
    return f"{FROM}.select('*', {options});"


FIXTURES = {
    "head-only": CREATE + select("{head: true}"),
    "head-and-count": CREATE + select("{count: 'exact', head: true}"),
    "head-first": CREATE + select("{ head: true, count: 'planned' }"),
    "quoted": CREATE + select("{ 'head': /* intentional */ true, \"count\": 'estimated', }"),
    "head-false": CREATE + select("{head: false, count: 'exact'}"),
    "unknown-options": CREATE + select("fromEnvironment()"),
    "override": CREATE + select("{head: true, head: false}"),
    "computed": CREATE + select("{[option]: true}"),
    "spread-after": CREATE + select("{head: true, ...configured}"),
    "spread-before": CREATE + select("{...configured, head: true}"),
    "mutation": CREATE + f"{FROM}.update({{id: 7}}).eq('id', 6).select('*', {{head: true}});",
    "mixed-line": CREATE + select("{head: true}") + " " + f"{FROM}.select('*');",
    "narrow": CREATE + f"{FROM}.select('id', {{head: true}});",
    "foreign": "db.from('fixture').select('*', {head: true});",
    "shadow": CREATE + f"function unrelated(client) {{ return {FROM}.select('*', {{head: true}}); }}",
    "implicit": CREATE + f"{FROM}.select();",
    "string-hint": CREATE + select("{ note: 'head:true' }"),
}


def independent_payload():
    source = """
      const data = [{name: 'fixture', notes: 'X'.repeat(2048)}];
      function read(columns, {head = false} = {}) {
        return [head ? 'HEAD' : 'GET', head ? 0 : Buffer.byteLength(JSON.stringify(data))];
      }
      function returnedMutation(columns) {
        return ['PATCH', Buffer.byteLength(JSON.stringify(data))];
      }
      console.log(JSON.stringify([read('*', {head: true}), read('*', {head: false}),
                                  returnedMutation('*', {head: true})]));
    """
    return json.loads(subprocess.check_output(["node", "-"], input=source.encode(), timeout=10))


def measure(contract):
    payloads = independent_payload()
    ordinary = digest(scan(ROOT / "benchmarks/fixtures/node"))
    rows = {}
    with TemporaryDirectory() as directory:
        path = Path(directory) / "sample.ts"
        for name in contract["scenarios"]:
            path.write_text(FIXTURES[name])
            observations = scan(path.parent)["findings"]
            lines = [row["line"] for row in observations if row["rule"] == "wildcard-select"]
            remaining = [row for row in observations if row["rule"] != "wildcard-select"]
            rows[name] = dict(lines=lines, other=digest(remaining), ordinary=ordinary,
                              payload=payloads if name == "head-only" else None)
    return rows


def compare(rows, baseline, contract):
    head, get, mutation = rows["head-only"]["payload"]
    return (all(row["lines"] == contract["lines"][key] and all(row[field] == baseline[key][field]
                for field in ("other", "ordinary", "payload")) for key, row in rows.items())
            and head == ["HEAD", 0] and get[0] == "GET" and mutation == ["PATCH", get[1]] and get[1] > 2048
            and sum(len(baseline[key]["lines"]) > len(row["lines"]) for key, row in rows.items()) == 4)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
