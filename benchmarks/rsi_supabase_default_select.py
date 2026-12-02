"""Check projection findings against fixed Supabase and unrelated method shapes."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.discovery import scan

SUITE = "supabase-implicit-column-projection"
PROTOCOL = "rsi/supabase-default-select-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_default_select.py"
SDK = "import { createClient } from '@supabase/supabase-js';\n"
CREATE = SDK + "const client = createClient('fixture.invalid', 'CODE_PRIVATE_VALUE');\n"
FROM = "client.from('fixture_people')"
FIXTURES = {
    "direct": CREATE + f"export function list() {{ return {FROM}.select(); }}",
    "alias-generic": "import { createClient as make } from '@supabase/supabase-js';\n"
                     "const client = make<Database>('fixture.invalid', 'CODE_PRIVATE_VALUE');\n"
                     "export const all = () => client\n .from('fixture_people')\n .select();",
    "browser": "import { createBrowserClient } from '@supabase/ssr';\n"
               f"const client = createBrowserClient('fixture.invalid', 'CODE_PRIVATE_VALUE');\n{FROM}.select();",
    "server": "import { createServerClient as make } from '@supabase/ssr';\n"
              f"const client = make('fixture.invalid', 'CODE_PRIVATE_VALUE', {{ cookies: {{}} }});\n{FROM}.select();",
    "schema": CREATE + "client.schema('private_scope').from('fixture_people').select();",
    "comments": CREATE + f"{FROM}.select( /* no requested columns: CODE_PRIVATE_VALUE */ );",
    "mutation": CREATE + f"{FROM}.update({{name: 'updated'}}).eq('id', 1).select();",
    "mutation-no-return": CREATE + f"{FROM}.delete().eq('id', 1);",
    "narrow": CREATE + f"{FROM}.select('id');",
    "count-only": CREATE + f"{FROM}.select(undefined, {{head: true, count: 'exact'}});",
    "foreign-lib": CREATE.replace("@supabase/supabase-js", "another-client") + f"{FROM}.select();",
    "mixed-calls": CREATE + f"document.querySelector('input').select();\n{FROM}.select();",
    "shadow": CREATE + f"export function unrelated(client) {{ return {FROM}.select(); }}",
    "factory-shadow": SDK + "function mock(createClient) {\n const client = createClient();\n"
                     f" return {FROM}.select();\n}}",
    "rebound": SDK + "let client = createClient('fixture.invalid', 'CODE_PRIVATE_VALUE');\n"
               f"client = unrelated();\n{FROM}.select();",
    "escaped": CREATE + f"handoff(client);\n{FROM}.select();",
    "legacy-explicit": "db.select('*');",
    "unknown-client": "import { client } from './client';\n" + f"{FROM}.select();",
    "masked-source": CREATE + f"const text = \"{FROM}.select()\";\n// {FROM}.select()",
}


def stub_response_bytes():
    source = """
      const row = {id: 1, name: 'Fixture', metadata: 'x'.repeat(4096)};
      function select(columns) {
        const chosen = columns === undefined ? Object.keys(row) : columns.split(',');
        const payload = [Object.fromEntries(chosen.map(key => [key, row[key]]))];
        return Buffer.byteLength(JSON.stringify(payload));
      }
      console.log(JSON.stringify([select(), select('id')]));
    """
    return json.loads(subprocess.check_output(["node", "-"], input=source.encode(), timeout=10))


def digest(value):
    return hashlib.sha256(as_json(value).encode()).hexdigest()


def measure(contract):
    payload = stub_response_bytes()
    ordinary = digest(scan(ROOT / "benchmarks/fixtures/node"))
    rows = {}
    with TemporaryDirectory() as directory:
        path = Path(directory) / "query.ts"
        for name in contract["scenarios"]:
            path.write_text(FIXTURES[name])
            report = scan(path.parent)
            findings = report["findings"]
            encoded = as_json(report)
            rows[name] = dict(lines=[row["line"] for row in findings if row["rule"] == "wildcard-select"],
                              other=digest([row for row in findings if row["rule"] != "wildcard-select"]),
                              ordinary=ordinary, private="CODE_PRIVATE_VALUE" not in encoded,
                              payload=payload if name == "direct" else None)
    return rows


def compare(rows, baseline, contract):
    return (all(row["lines"] == contract["lines"][key] and row["private"] is True and all(
        row[field] == baseline[key][field] for field in ("other", "ordinary", "payload")) for key, row in rows.items())
        and rows["direct"]["payload"][0] > 100 * rows["direct"]["payload"][1]
        and sum(bool(row["lines"]) and not baseline[key]["lines"] for key, row in rows.items()) >= 7)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
