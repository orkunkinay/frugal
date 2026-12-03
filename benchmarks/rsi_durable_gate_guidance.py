"""Test source-specific guidance against the active local lesson catalogue."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json, load
from scripts.rsi import retrieve_from_scan

SUITE = "scoped-durable-gate-guidance"
PROTOCOL = "rsi/durable-gate-guidance-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_gate_guidance.py"
TRACE = "benchmarks/durable_local/routing_fixture.mjs"
GATE_LESSON = "route-independent-responses-before-object-gates"
ALARM_LESSON = "check-durable-alarm-duplicate-timestamps"
GATE = {"route.mjs": (ROOT / TRACE).read_text(encoding="utf-8")}
BINDING = {"wrangler.json": '{"durable_objects":{"bindings":[{"name":"CLOCK","class_name":"Clock"}]}}'}
FIXTURES = {
    "gate": (GATE, (), None),
    "gate-capped": (GATE, (), 750),
    "mixed": ({**GATE, **BINDING}, (), None),
    "binding": (BINDING, (), None),
    "alarm-explicit": (BINDING, ("durable-object-alarms",), None),
    "cloudflare": ({"wrangler.json": '{"name":"worker"}'}, (), None),
    "supabase": ({"package.json": '{"dependencies":{"@supabase/supabase-js":"0.0.0"}}'}, (), None),
}


def measure(contract):
    knowledge = load(ROOT / "rsi/knowledge.json")
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        rows = {}
        for scenario in contract["scenarios"]:
            folder = root / scenario
            folder.mkdir()
            files, topics, limit = FIXTURES[scenario]
            for name, content in files.items():
                (folder / name).write_text(content, encoding="utf-8")
            with patch.object(discovery, "read_source", wraps=discovery.read_source) as reads:
                reports = [discovery.scan(folder), discovery.scan(folder, brief=2)]
            choices = [retrieve_from_scan(knowledge, report, topics, 1, lesson_bytes=limit) for report in reports]
            rows[scenario] = dict(ids=[[item["id"] for item in choice["lessons"]] for choice in choices],
                                  bytes=[len(as_json(choice["lessons"], compact=True).encode()) for choice in choices],
                                  report=sha256(as_json(reports).encode()).hexdigest(), reads=reads.call_count)
    return rows


def compare(rows, reference, contract):
    for name, row in rows.items():
        before = reference[name]
        if any(row[key] != before[key] for key in ("report", "reads")):
            return False
        if name in contract["targeted"]:
            if row["ids"] != [[GATE_LESSON], [GATE_LESSON]] or any(size > contract["gate_cap"] for size in row["bytes"]):
                return False
            if name != "gate-capped" and any(after * 2 > prior for after, prior in zip(row["bytes"], before["bytes"], strict=True)):
                return False
        elif name == "binding":
            if (row["ids"] != [[contract["binding_lesson"]], [contract["binding_lesson"]]]
                    or any(after > prior for after, prior in zip(row["bytes"], before["bytes"], strict=True))):
                return False
        elif name == "alarm-explicit":
            if row["ids"] != [[ALARM_LESSON], [ALARM_LESSON]]:
                return False
        elif row != before:
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(TRACE,))
