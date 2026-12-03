"""Verify source-scoped Supabase Realtime transport and potential meter evidence."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json
from engine.trace import trace_many

SUITE = "supabase-realtime-transport-discovery"
PROTOCOL = "rsi/supabase-realtime-discovery-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_realtime_discovery.py"
IMPORT = 'import { createClient } from "@supabase/supabase-js";\n'
CLIENT = IMPORT + 'const client = createClient("PRIVATE_LITERAL_FIXTURE","TOKEN_STUB");\n'
CHANNEL = 'client.channel("PRIVATE_LITERAL_FIXTURE")'
ENTRY = "app/api/example/route.ts"
OTHER = "app/api/socket/route.ts"
BROADCAST = "supabase-realtime-broadcast"
SUBSCRIBER = "supabase-realtime-subscriptions"


def fixture(name):
    examples = {
        "direct-http": CLIENT + CHANNEL + '.httpSend("next",{});',
        "subscribed": CLIENT + CHANNEL + '.on("broadcast",{},fn).subscribe();',
        "declared-http": CLIENT + "const room = " + CHANNEL + ';\nroom.httpSend("next",{});',
        "declared-subscribe": CLIENT + "const room = " + CHANNEL + ';\nroom.on("broadcast",{},fn);\nroom.subscribe();',
        "alias": CLIENT.replace("createClient }", "createClient as make }").replace("= createClient(", "= make(")
                                + CHANNEL + ".subscribe().httpSend('next', {});",
        "unopened": CLIENT + CHANNEL + ';',
        "implicit-send": CLIENT + CHANNEL + '.send({ type:"broadcast" });',
        "dotted-factory": IMPORT + 'const client = wrapper.createClient("PRIVATE_LITERAL_FIXTURE");\n' + CHANNEL + ".subscribe();",
        "wrong-client": CLIENT.replace('@supabase/supabase-js', './other') + CHANNEL + ".subscribe();",
        "escaped-client": CLIENT + "const alias = client;\n" + CHANNEL + ".subscribe();",
        "escaped-channel": CLIENT + "const room = " + CHANNEL + ";\nqueue(room);\nroom.subscribe();",
        "shadowed-client": CLIENT + "function inner(client) { " + CHANNEL + ".subscribe(); }",
        "shadowed-channel": CLIENT + "const room = " + CHANNEL + ";\nfunction inner(room) { room.subscribe(); }\nroom.subscribe();",
        "masked": CLIENT + "// " + CHANNEL + ".subscribe();\n" + f"const example = {chr(96)}{CHANNEL}.httpSend(){chr(96)};",
        "projection-control": CLIENT + 'client.from("PRIVATE_LITERAL_FIXTURE").select();',
        "mixed-projection": CLIENT + 'client.from("PRIVATE_LITERAL_FIXTURE").select();\n' + CHANNEL + ".subscribe();",
        "unrelated-method": CLIENT + CHANNEL + '.unsubscribe().subscribe();',
    }
    if name == "separate-routes":
        return {ENTRY: CLIENT + CHANNEL + '.httpSend("next",{});', OTHER: CLIENT + CHANNEL + ".subscribe();"}
    return {ENTRY: examples[name]}


def measure(contract):
    results = {}
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        for name in contract["scenarios"]:
            folder = root / name
            sources = fixture(name)
            for relative, data in sources.items():
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(data, encoding="utf-8")
            with patch.object(discovery, "read_source", wraps=discovery.read_source) as read:
                full = discovery.scan(folder)
            traces = trace_many(full, tuple(sources))
            details = {entry: {key: [service["line"], service["kind"], service["meters"]]
                               for key, service in row["services"].items() if key in (SUBSCRIBER, BROADCAST)}
                       for entry, row in traces.items()}
            results[name] = dict(details=details, reads=read.call_count,
                                 private=("PRIVATE_LITERAL_FIXTURE" in as_json([full, traces]) or "TOKEN_STUB" in as_json(full)),
                                 findings=[row["rule"] for row in full["findings"]],
                                 base=[row["kind"] for row in full["providers"].get("supabase", [])])
    return results


def compare(rows, prior, contract):
    for name, row in rows.items():
        baseline = prior[name]
        expected = contract["expected"].get(name, {})
        if (any(baseline["details"].values()) or row["private"]
                or any(row[key] != baseline[key] for key in ("reads", "findings", "base"))):
            return False
        actual = {key: value for key, value in row["details"].items() if value}
        if actual != expected:
            return False
    return rows["projection-control"]["findings"] == rows["mixed-projection"]["findings"] == ["wildcard-select"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
