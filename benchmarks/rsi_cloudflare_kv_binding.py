"""Compare redacted Workers KV binding evidence without additional source reads."""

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

SUITE = "wrangler-kv-binding-evidence"
PROTOCOL = "rsi/cloudflare-kv-binding-protocol-v1.json"
HARNESS = "benchmarks/rsi_cloudflare_kv_binding.py"
SERVICE = "cloudflare-kv"
PRIVATE = "PRIVATE_KV_VALUE"
BINDING = dict(binding=PRIVATE)
LIVE = dict(BINDING, id=PRIVATE, preview_id=PRIVATE, remote=True)
KNOWLEDGE = dict(version=1, entries={"scoped-kv": dict(lesson="fixture", status="validated",
                 tags=["cloudflare", "workers-kv"], requires_evidence_topics=["workers-kv"])})


def config(bindings, **settings):
    return as_json(dict(settings, kv_namespaces=bindings))


FIXTURES = {
    "root": ("wrangler.json", config([LIVE, LIVE, BINDING])),
    "preview-only": ("worker/wrangler.toml", f'[[kv_namespaces]]\nbinding="{PRIVATE}"\npreview_id="{PRIVATE}"\n'),
    "mixed-tree": ("wrangler.jsonc", (
        '{/* Review bindings only */"kv_namespaces":[{"binding":"PRIVATE_KV_VALUE","id":true,"remote":"PRIVATE_KV_VALUE",},],'
        '"env":{"PRIVATE_KV_VALUE":{"kv_namespaces":[{"binding":"PRIVATE_KV_VALUE","preview_id":" ", "remote":false,},],},'
        '"without_binding":{"observability":{"enabled":true},},},'
        '"d1_databases":[{"binding":"DB","database_id":"unrelated"}],}'
    )),
    "environment": ("worker/wrangler.toml", f'[[env.{PRIVATE}.kv_namespaces]]\nbinding="{PRIVATE}"\nid="{PRIVATE}"\nremote=true\n'),
    "escaped": ("wrangler.json", f'{{"kv_\\u006eamespaces":[{{"binding":"{PRIVATE}"}}]}}'),
    "truncated": ("wrangler.toml", "".join(
        f'[[env.{PRIVATE}_{index}.kv_namespaces]]\nbinding="{PRIVATE}"\n' for index in range(67)
    )),
    "bad-targets": ("wrangler.json", config([dict(BINDING, id=None, preview_id=1, remote=0),
                                              dict(BINDING, id=" ", remote=False)])),
    "nested": ("wrangler.json", as_json(dict(vars=dict(kv_namespaces=[LIVE])))),
    "comment": ("wrangler.jsonc", f'{{/* "kv_namespaces":[{{"binding":"{PRIVATE}"}}] */ "name":"worker"}}'),
    "wrong-shape": ("wrangler.json", config(LIVE)),
    "invalid-binding": ("wrangler.json", config([dict(id=PRIVATE), dict(binding=True), dict(binding=" ")])),
    "other-file": ("not-wrangler.json", config([LIVE])),
    "workers-only": ("wrangler.json", '{"name":"worker"}'),
    "broken-config": ("wrangler.jsonc", '{"kv_namespaces":[')
}


def inspect(root, fixture):
    name, source = fixture
    path = root / name
    path.parent.mkdir(parents=True)
    path.write_text(source, encoding="utf-8")
    loader = discovery.read_source
    calls = []

    def read(path):
        calls.append(path.relative_to(root).as_posix())
        return loader(path)

    with patch.object(discovery, "read_source", side_effect=read):
        report, brief = discovery.scan(root), discovery.scan(root, brief=1)
    private = all(PRIVATE not in as_json(item) for item in (report, brief))
    selected = [bool(retrieve_from_scan(KNOWLEDGE, item, (), 1)["lessons"]) for item in (report, brief)]
    detail = report.pop("cloudflare_kv", [])
    omitted = report.pop("cloudflare_kv_omitted", 0)
    traces = report["providers"].pop(SERVICE, [])
    if SERVICE in brief["providers"]:
        brief["providers"].remove(SERVICE)
    graph = report["graph"]
    service = "service:" + SERVICE
    meters = [node["id"] for node in graph["nodes"] if node["id"].startswith(f"meter:{SERVICE}/")]
    remove_nodes = {service, *meters}
    graph["nodes"] = [node for node in graph["nodes"] if node["id"] not in remove_nodes]
    edges = [edge for edge in graph["edges"] if {edge["source"], edge["target"]} & remove_nodes]
    graph["edges"] = [edge for edge in graph["edges"] if edge not in edges]
    evidence_shape = all(trace == dict(path=name, line=1, kind="kv-binding") for trace in traces)
    expected_edges = [{"source": f"file:{name}", "target": service, "relationship": "kv-binding"}] if traces else []
    expected_edges += [dict(source=service, target=meter, relationship="possible-meter") for meter in meters]
    attributes = ("scope", "binding_declarations", "id", "preview_id", "remote")
    return dict(settings=[[row[key] for key in attributes] for row in detail[:2]], capped=len(detail), omitted=omitted,
                paths=[trace["path"] for trace in traces], evidence_shape=evidence_shape,
                graph=edges == expected_edges and all(row["path"] == name for row in detail),
                meters=[meter.split("/", 1)[1] for meter in meters], selected=selected,
                private=private, reads=calls, prior=sha256(as_json([report, brief]).encode()).hexdigest())


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        return {name: inspect(root / name, FIXTURES[name]) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        previous = baseline[name]
        expected = contract["positive"].get(name, {})
        detail = expected.get("settings", [])
        if not (previous["paths"] == [] and row["paths"] == expected.get("paths", [])
                and row["settings"] == detail and row["capped"] == expected.get("capped", len(detail))
                and row["omitted"] == expected.get("omitted", 0) and row["graph"] and row["evidence_shape"]
                and row["meters"] == (contract["meters"] if expected else [])
                and row["selected"] == [bool(expected)] * 2 and row["private"]
                and row["reads"] == previous["reads"] and row["prior"] == previous["prior"]):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
