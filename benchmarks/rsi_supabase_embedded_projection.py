"""Check static embedded projection shape and synthetic nested response bytes."""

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

SUITE = "supabase-embedded-wildcard-projection"
PROTOCOL = "rsi/supabase-embedded-projection-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_embedded_projection.py"
INPUTS = ("benchmarks/rsi_supabase_default_select.py",)
RULE = "embedded-wildcard-select"


def projection(args):
    return CREATE + f"{FROM}.select({args});"


FIXTURES = {
    "basic": projection("'id, related(*)'"),
    "aliased": projection("'id, rows:related!inner(*)'"),
    "after-column": projection("'id, related(id, *)'"),
    "nested": projection("'id, related(id, children(*))'"),
    "static-template": projection("`id,\n related( * )`"),
    "quoted-relation": projection("'id, \"Work Items\"(*)'"),
    "spread": projection("'id, ...related(*)'"),
    "mutation": CREATE + f"{FROM}.update({{id: 8}}).eq('id', 7).select('id, related(*)');",
    "narrow": projection("'id, related(id, name)'"),
    "empty": projection("'id, related()'"),
    "aggregate": projection("'id, related(count()), count(*), amount.sum()'"),
    "quoted-field": projection("'id, \"related(*)\"'"),
    "top-only": projection("'*, related(id)'"),
    "dynamic": projection("`id, related(${dynamic}, *)`"),
    "computed": projection("'id, related(*)' + extra"),
    "head-only": projection("'id, related(*)', {head: true, count: 'exact'}"),
    "foreign": "client.from('fixture_people').select('id, related(*)');",
    "shadow": CREATE + f"function fixture(client) {{return {FROM}.select('id, related(*)');}}",
    "unbalanced": projection("'id, related(*, nested(id)'"),
    "escaped": projection(r"'id, related(\x2a)'"),
}


def payloads():
    stub = """
      function report(parents, children) {
        const records = Array.from({length: parents}, (_, index) => ({id:index+1,
          related:Array.from({length:children}, (_, child) => ({id:child+1, padding:'x'.repeat(2048)}))}));
        const focused = records.map(({id, related}) => ({id, related:related.map(({id}) => ({id}))}));
        const actual = data => data.map(row => [row.id, row.related.map(child => child.id)]);
        const size = data => Buffer.byteLength(JSON.stringify(data));
        return [size(records), size(focused), JSON.stringify(actual(records)) === JSON.stringify(actual(focused))];
      }
      console.log(JSON.stringify([report(1, 1), report(2, 4)]));
    """
    return json.loads(subprocess.check_output(["node", "-"], input=stub.encode(), timeout=10))


def measure(contract):
    evidence = payloads()
    ordinary = digest(scan(ROOT / "benchmarks/fixtures/node"))
    rows = {}
    with TemporaryDirectory() as directory:
        target = Path(directory) / "query.ts"
        for name in contract["scenarios"]:
            target.write_text(FIXTURES[name])
            findings = scan(target.parent)["findings"]
            rows[name] = dict(lines=[row["line"] for row in findings if row["rule"] == RULE],
                              other=digest([row for row in findings if row["rule"] != RULE]), ordinary=ordinary,
                              payload=evidence if name == "basic" else None)
    return rows


def compare(rows, baseline, contract):
    small, large = rows["basic"]["payload"]
    return (all(row["lines"] == ([3] if key in contract["positive"] else []) and all(
        row[field] == baseline[key][field] for field in ("other", "ordinary", "payload")) for key, row in rows.items())
            and small[2] is True and large[2] is True and large[0] - large[1] == 8 * (small[0] - small[1])
            and small[0] - small[1] > 2048 and not any(row["lines"] for row in baseline.values()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
