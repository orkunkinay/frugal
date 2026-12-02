"""Validate a narrow asyncio gather signal and preserve pre-existing findings."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine.discovery import scan
from scripts.rsi import scan_topics

SUITE = "asyncio-eager-comprehension-signal"
PROTOCOL = "rsi/async-gather-signal-protocol-v1.json"
HARNESS = "benchmarks/rsi_async_gather_signal.py"
RULE = "eager-async-gather"
SECRET = "PRIVATE_STUB_PAYLOAD"


def function(imports, line, signature="client, items", prefix=""):
    return f"{imports}\nasync def run({signature}):\n{prefix}    return await {line}\n"


CASES = {
    "module": function("import asyncio", f"asyncio.gather(*(client.request(x, '{SECRET}') for x in items))"),
    "alias": function("import asyncio as aio", "aio.gather(*[client.execute(x) for x in items])"),
    "named": function("from asyncio import gather", "gather(*(run_one(x) for x in items))"),
    "named-alias": function("from asyncio import gather as run_all", "run_all(*(run_one(x) for x in items))"),
    "attribute-collection": function("import asyncio", "asyncio.gather(*(client.request(x) for x in client.jobs))"),
    "separate-parameters": function("import asyncio", "asyncio.gather(client.request(1), client.request(2))"),
    "prebuilt": function("import asyncio", "asyncio.gather(*tasks)", "tasks"),
    "fixed-small": function("import asyncio", "asyncio.gather(*(work(x) for x in range(3)))"),
    "sliced": function("import asyncio", "asyncio.gather(*(work(x) for x in items[:16]))"),
    "nested": function("import asyncio", "asyncio.gather(*(work(a, b) for a in items for b in items))"),
    "async-comp": function("import asyncio", "asyncio.gather(*[work(x) async for x in items])"),
    "not-made-here": function("import asyncio", "asyncio.gather(*(catalog[x] for x in items))"),
    "other-library": function("import trio as aio", "aio.gather(*(client.execute(x) for x in items))"),
    "shadow-parameter": function("import asyncio as aio", "aio.gather(*(client.execute(x) for x in items))", "client, items, aio"),
    "shadow-assignment": function("import asyncio as aio", "aio.gather(*(client.execute(x) for x in items))",
                                  prefix="    aio = client\n"),
    "shadow-import": function("import asyncio as aio\nfrom app import runner as aio",
                              "aio.gather(*(client.execute(x) for x in items))"),
    "shadow-pattern": function("from asyncio import gather", "gather(*(client.execute(x) for x in items))",
                               prefix="    match client:\n        case {'worker': gather}:\n            pass\n"),
    "shadow-comprehension": function("import asyncio as aio", "aio.gather(*(client.execute(x) for x in items))",
                                     prefix="    local = [aio for aio in items]\n"),
    "wildcard": function("from asyncio import gather\nfrom app import *", "gather(*(client.execute(x) for x in items))"),
    "monkeypatch": function("import asyncio", "asyncio.gather(*(client.execute(x) for x in items))",
                            prefix="    asyncio.gather = client.gather\n"),
    "unconfirmed-local": function("import os", "aio.gather(*(client.execute(x) for x in items))",
                                   prefix="    import asyncio as aio\n"),
    "ordinary": function("import httpx", "client.request('GET', 'literal')"),
}


def measure(contract):
    rows = {}
    with TemporaryDirectory() as directory:
        path = Path(directory) / "service.py"
        for key in contract["scenarios"]:
            path.write_text(CASES[key])
            report = scan(directory)
            brief = scan(directory, brief=4)
            selected = [row for row in report["findings"] if row["rule"] == RULE]
            other = [row for row in report["findings"] if row["rule"] != RULE]
            rendered = as_json(report)
            topics, _ = scan_topics(report)
            rows[key] = dict(lines=[row["line"] for row in selected], path=all(row["path"] == "service.py" for row in selected),
                             other=sha256(as_json(other).encode()).hexdigest(), sanitized=SECRET not in rendered,
                             brief=[row["line"] for row in brief["findings"] if row["rule"] == RULE],
                             topic="asyncio" in topics)
    return rows


def compare(rows, baseline, contract):
    return all(row["lines"] == contract["lines"].get(key, []) and row["brief"] == row["lines"]
               and row["path"] is True and row["sanitized"] is True and row["topic"] is (key in contract["lines"])
               and row["other"] == baseline[key]["other"] and not baseline[key]["lines"] for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
