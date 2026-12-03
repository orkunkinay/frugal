"""Compare bounded D1 declaration evidence and unrelated scan output."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery, wrangler
from engine.data import as_json
from scripts.rsi import retrieve_from_scan

SUITE = "wrangler-d1-binding-evidence"
PROTOCOL = "rsi/d1-binding-protocol-v1.json"
HARNESS = "benchmarks/rsi_d1_binding.py"
SERVICE = "cloudflare-d1"
PRIVATE = "PRIVATE_D1_REFERENCE"
BINDING = {"binding": PRIVATE}
BOUND = dict(BINDING, database_id=PRIVATE, database_name=PRIVATE, preview_database_id=PRIVATE)


def config(bindings):
    return as_json({"d1_databases": bindings})


FIXTURES = {
    "explicit": {"wrangler.json": config([BOUND, BOUND])},
    "draft": {"wrangler.json": config([BINDING])},
    "mixed": {"worker/wrangler.jsonc": (
        '{"observability":{"enabled":true}, "r2_buckets":[{"binding":"DATA"}],'
        '"d1_databases":[{"binding":"PRIVATE_D1_REFERENCE","database_id":true,},],'
        '"env":{"PRIVATE_D1_REFERENCE":{"d1_databases":[{"binding":"PRIVATE_D1_REFERENCE",},],},'
        '"without_binding":{"observability":{"enabled":true},},},}'
    )},
    "environment": {"worker/wrangler.toml": (
        f'[[env.{PRIVATE}.d1_databases]]\nbinding="{PRIVATE}"\ndatabase_id="{PRIVATE}"\n'
    )},
    "escaped": {"wrangler.json": f'{{"d1_\\u0064atabases":[{{"binding":"{PRIVATE}"}}]}}'},
    "bad-id": {"wrangler.json": config([dict(BINDING, database_id=" "), BINDING,
                                       dict(BINDING, database_id=None), BOUND])},
    "capped": {"wrangler.toml": "".join(
        f'[[env.{PRIVATE}_{index}.d1_databases]]\nbinding="{PRIVATE}"\n' for index in range(67)
    )},
    "nested": {"wrangler.json": as_json({"vars": {"d1_databases": [BOUND]}})},
    "absent": {"wrangler.toml": 'name = "worker"\n'},
    "commented": {"wrangler.jsonc": '{/* "d1_databases":[{"binding":"PRIVATE_D1_REFERENCE"}] */ "name":"worker"}'},
    "wrong-shape": {"wrangler.json": config(BOUND)},
    "wrong-binding": {"wrangler.json": config([{"binding": " "}, {"binding": True}, {"database_id": PRIVATE}])},
    "wrong-file": {"other.json": config([BOUND])},
}


def inspect(folder, files):
    for name, source in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")
    loader = discovery.read_source
    calls = []

    def read(path):
        calls.append(path.relative_to(folder).as_posix())
        return loader(path)

    with patch.object(discovery, "read_source", side_effect=read), patch.object(
        wrangler, "wrangler_sections", wraps=wrangler.wrangler_sections
    ) as parser:
        full, brief = discovery.scan(folder), discovery.scan(folder, brief=1)
    private = all(PRIVATE not in as_json(report) for report in (full, brief))
    lesson = dict(version=1, entries={"d1": dict(lesson="local fixture", status="validated",
                  tags=["cloudflare", "d1"], requires_evidence_topics=["d1"])})
    picked = [[item["id"] for item in retrieve_from_scan(lesson, report, (), 1)["lessons"]]
              for report in (full, brief)]
    detail = full.pop("cloudflare_d1", [])
    omitted = full.pop("cloudflare_d1_omitted", 0)
    counts = [[row["scope"], row["binding_declarations"], row["database_id_present"],
               row["database_id_omitted"], row["database_id_unresolved"]] for row in detail]
    sources = full["providers"].pop(SERVICE, [])
    if SERVICE in brief["providers"]:
        brief["providers"].remove(SERVICE)
    graph = full["graph"]
    service = f"service:{SERVICE}"
    meters = [node["id"] for node in graph["nodes"] if node["id"].startswith(f"meter:{SERVICE}/")]
    new_nodes = {service, *meters}
    graph["nodes"] = [node for node in graph["nodes"] if node["id"] not in new_nodes]
    new_edges = [edge for edge in graph["edges"] if {edge["source"], edge["target"]} & new_nodes]
    graph["edges"] = [edge for edge in graph["edges"] if edge not in new_edges]
    paths = [item["path"] for item in sources]
    expected_edges = [dict(source="file:" + path, target=service, relationship="d1-binding") for path in paths]
    expected_edges += [dict(source=service, target=meter, relationship="possible-meter") for meter in meters]
    return dict(counts=counts[:2], size=len(counts), omitted=omitted, paths=paths,
                source_shape=all(item["kind"] == "d1-binding" and item["line"] == 1 for item in sources)
                and all(row["path"] in paths for row in detail), meters=[meter.split("/", 1)[1] for meter in meters],
                graph=expected_edges == new_edges, picked=picked, reads=calls, parses=parser.call_count, private=private,
                existing=sha256(as_json([full, brief]).encode()).hexdigest())


def compare(rows, baseline, contract):
    for name, target in contract["expected"].items():
        row, prior = rows[name], baseline[name]
        if not (not prior["paths"] and row["paths"] == target.get("paths", [])
                and row["counts"] == target.get("counts", [])
                and row["size"] == target.get("size", len(row["counts"]))
                and row["omitted"] == target.get("omitted", 0)
                and row["meters"] == (contract["meters"] if target else [])
                and row["picked"] == ([["d1"], ["d1"]] if target else [[], []])
                and row["source_shape"] and row["graph"] and row["private"]
                and all(row[key] == prior[key] for key in ("reads", "parses", "existing"))):
            return False
    return True


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        return {name: inspect(root / name, FIXTURES[name]) for name in contract["scenarios"]}


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
