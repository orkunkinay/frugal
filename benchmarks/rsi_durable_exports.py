"""Keep Wrangler export declarations separate from billable activity."""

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

SUITE = "wrangler-durable-object-export-evidence"
PROTOCOL = "rsi/durable-export-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_exports.py"
SERVICE = "cloudflare-durable-objects"
NODE = "service:" + SERVICE
PRIVATE = "PRIVATE_DO_EXPORT"
TYPE = {"type": "durable-object"}
SQLITE = dict(TYPE, storage="sqlite")
LEGACY = dict(TYPE, storage="legacy-kv", state="created")
DELETED = dict(TYPE, state="deleted")
KINDS = ("live_sqlite", "live_legacy_kv", "receiving", "deleted", "renamed", "transferred", "unresolved")


def config(exports, **rest):
    return as_json(dict(exports=exports, **rest))


FIXTURES = {
    "mixed": {"worker/wrangler.jsonc": "/* local declaration */" + config(
        {PRIVATE: SQLITE, PRIVATE + "Legacy": LEGACY, PRIVATE + "Retired": DELETED,
         PRIVATE + "Rename": dict(TYPE, state="renamed", renamed_to=PRIVATE),
         PRIVATE + "Outbound": dict(TYPE, state="transferred", transferred_to=PRIVATE),
         PRIVATE + "Inbound": dict(SQLITE, state="expecting-transfer", transfer_from=PRIVATE),
         PRIVATE + "Workflow": {"type": "workflow"}},
        durable_objects={"bindings": [{"name": PRIVATE, "class_name": PRIVATE}]},
        env={PRIVATE: {"exports": {PRIVATE: LEGACY}}, "inherits": {}},
    )},
    "toml-only": {"wrangler.toml": f'[exports.{PRIVATE}]\ntype="durable-object"\nstorage="sqlite"\n'},
    "tombstone": {"wrangler.json": config({PRIVATE: DELETED})},
    "invalid": {"wrangler.json": config(
        {PRIVATE: TYPE, PRIVATE + "Gone": DELETED,
         PRIVATE + "DeadTarget": dict(TYPE, state="renamed", renamed_to=PRIVATE + "Gone"),
         PRIVATE + "Self": dict(TYPE, state="renamed", renamed_to=PRIVATE + "Self"),
         PRIVATE + "BadState": dict(TYPE, state=[]),
         PRIVATE + "Conflicting": dict(SQLITE, state="deleted"),
         PRIVATE + "BadTransfer": dict(SQLITE, state="expecting-transfer", transfer_from=" "),
         PRIVATE + "BadContainer": dict(LEGACY, container=PRIVATE)},
        migrations=[{"tag": PRIVATE, "new_sqlite_classes": [PRIVATE]}],
    )},
    "escaped": {"wrangler.json": r'{"exports":{"PRIVATE_DO_EXPORT":{"type":"durable-\u006fbject","storage":"sqlite"}}}'},
    "capped": {"wrangler.toml": "".join(f'[env.{PRIVATE}_{i}.exports.{PRIVATE}]\ntype="durable-object"\nstorage="sqlite"\n'
                                        for i in range(67))},
    "non-object": {"wrangler.json": config({PRIVATE: {"type": "workflow"}}, vars={"exports": {PRIVATE: SQLITE}})},
    "commented": {"wrangler.jsonc": "{/* " + config({PRIVATE: SQLITE}) + ' */ "name":"worker"}'},
    "wrong-file": {"worker.json": config({PRIVATE: SQLITE})},
    "bindings-only": {"wrangler.json": as_json({"durable_objects": {"bindings": [{"name": PRIVATE, "class_name": PRIVATE}]}})},
}


def scan(folder):
    with patch.object(discovery, "read_source", wraps=discovery.read_source) as reads, patch.object(
        wrangler, "wrangler_sections", wraps=wrangler.wrangler_sections
    ) as parses:
        full, brief = discovery.scan(folder), discovery.scan(folder, brief=1)
    clean = PRIVATE not in as_json([full, brief])
    summaries = full.pop("cloudflare_durable_exports", [])
    omitted = full.pop("cloudflare_durable_exports_omitted", 0)
    sources = full["providers"].get(SERVICE, [])
    export_sources = [entry for entry in sources if entry["kind"] == "durable-object-export"]
    retained = [entry for entry in sources if entry not in export_sources]
    graph = full["graph"]
    visible = SERVICE in brief["providers"]
    export_edges = [edge for edge in graph["edges"] if edge["relationship"] == "durable-object-export"]
    linked = export_edges == [dict(source="file:" + entry["path"], target=NODE, relationship="durable-object-export")
                              for entry in export_sources]
    graph["edges"] = [edge for edge in graph["edges"] if edge["relationship"] != "durable-object-export"]
    if export_sources and not retained:
        del full["providers"][SERVICE]
        brief["providers"].remove(SERVICE)
        graph["nodes"] = [node for node in graph["nodes"] if node["id"] != NODE]
    elif export_sources:
        full["providers"][SERVICE] = retained
    meters = [node["id"] for node in graph["nodes"] if node["id"].startswith(f"meter:{SERVICE}/")]
    if export_sources and not retained:
        # Config files can also be ordinary Cloudflare signals. Only remove files the export newly added.
        used = {edge[part] for edge in graph["edges"] for part in ("source", "target")}
        files = {"file:" + entry["path"] for entry in export_sources}
        graph["nodes"] = [node for node in graph["nodes"] if node["id"] not in files or node["id"] in used]
    return dict(slices=[[s["scope"], *[s[key] for key in KINDS], s["mixed_migrations"]] for s in summaries[:2]],
                count=len(summaries), omitted=omitted, entries=[entry["path"] for entry in export_sources],
                visible=visible, meters=len(meters), clean=clean, linked=linked,
                reads=reads.call_count, parses=parses.call_count,
                original=sha256(as_json([full, brief]).encode()).hexdigest())


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        results = {}
        for name in contract["scenarios"]:
            folder = root / name
            for relative, content in FIXTURES[name].items():
                path = folder / relative
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(content, encoding="utf-8")
            results[name] = scan(folder)
        return results


def compare(rows, baseline, contract):
    for name, target in contract["expected"].items():
        row, before = rows[name], baseline[name]
        slices = target.get("slices", [])
        if not (before["entries"] == [] and row["slices"] == slices and row["entries"] == target.get("entries", [])
                and row["count"] == target.get("count", len(slices)) and row["omitted"] == target.get("omitted", 0)
                and row["visible"] is target.get("visible", False) and row["clean"] is True and row["linked"] is True
                and all(row[key] == before[key] for key in ("meters", "reads", "parses", "original"))):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
