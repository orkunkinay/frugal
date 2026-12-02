"""Find declared telemetry settings without resolving a live Worker configuration."""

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

SUITE = "wrangler-observability-declaration-evidence"
PROTOCOL = "rsi/wrangler-observability-protocol-v1.json"
HARNESS = "benchmarks/rsi_wrangler_observability.py"
SERVICE = "cloudflare-observability"
PRIVATE = "PRIVATE_TELEMETRY_REFERENCE"

FIXTURES = {
    "root": {"wrangler.json": '{"observability":{"enabled":true,"head_sampling_rate":0.25}}'},
    "nested": {"wrangler.toml": (
        "[observability]\nenabled = true\n"
        f"[observability.logs]\nenabled = true\ninvocation_logs = false\npersist = false\ndestinations = ['{PRIVATE}']\n"
        "[observability.traces]\nenabled = true\nhead_sampling_rate = 0.01\npersist = true\n"
    )},
    "environment": {"worker/wrangler.jsonc": (
        '{"observability":{"enabled":true}, "env": {"PRIVATE_TELEMETRY_REFERENCE":{"observability":'
        '{"enabled":false,"logs":{"enabled":true,"head_sampling_rate":0,},},},},}'
    )},
    "escaped": {"wrangler.json": '{"\\u006fbservability":{"enabled":false}}'},
    "r2-together": {"wrangler.json": '{"observability":{"logs":{"enabled":true}},'
                                     '"r2_buckets":[{"binding":"OBJECTS","bucket_name":"PRIVATE_TELEMETRY_REFERENCE"}]}'},
    "invalid": {"wrangler.json": '{"observability":{"enabled":"true","head_sampling_rate":10,'
                                  '"logs":{"head_sampling_rate":-0.1,"enabled":true,"persist":1},'
                                  '"traces":{"head_sampling_rate":true,"destinations":[""]}}}'},
    "non-finite": {"wrangler.toml": "[observability]\nhead_sampling_rate = nan\n"},
    "unrelated": {"wrangler.json": '{"vars":{"observability":{"enabled":true}}}'},
    "comment-only": {"wrangler.jsonc": '{ /* "observability":{"enabled":true} */ "name":"worker"}'},
    "ordinary": {"wrangler.toml": 'name = "worker"\nmain = "src/worker.ts"\n'},
    "broken": {"wrangler.jsonc": '{"observability":{ "enabled": true'},
    "empty": {"wrangler.json": '{"observability":{"logs":{},"traces":{}}}'},
    "wrong-file": {"other.json": '{"observability":{"enabled":true}}'},
    "capped": {"wrangler.json": as_json({"env": {
        f"{PRIVATE}-{i}": {"observability": {"enabled": True}} for i in range(70)
    }})},
}


def snapshot(report):
    return sha256(as_json(report).encode("ascii")).hexdigest()


def observe(folder, files):
    for path, source in files.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(source, encoding="utf-8")
    reader = discovery.read_source
    paths = []

    def read(path):
        paths.append(path.relative_to(folder).as_posix())
        return reader(path)

    with patch.object(discovery, "read_source", side_effect=read):
        report = discovery.scan(folder)
        full_reads = sorted(paths)
        paths.clear()
        brief = discovery.scan(folder, brief=1)
        brief_reads = sorted(paths)
    private = PRIVATE not in as_json(report) and PRIVATE not in as_json(brief)
    declarations = report.pop("cloudflare_observability", None)
    overflow = report.pop("cloudflare_observability_omitted", None)
    providers = report["providers"].pop(SERVICE, None)
    if SERVICE in brief["providers"]:
        brief["providers"].remove(SERVICE)
        seen = True
    else:
        seen = False
    graph = report["graph"]
    related = {"service:" + SERVICE}
    meters = [node["id"] for node in graph["nodes"] if node["id"].startswith("meter:" + SERVICE + "/")]
    related.update(meters)
    graph["nodes"] = [node for node in graph["nodes"] if node["id"] not in related]
    graph["edges"] = [edge for edge in graph["edges"]
                      if edge["source"] not in related and edge["target"] not in related]
    if declarations is not None:
        declarations = [dict(row) for row in declarations]
        for row in declarations:
            for detail in (row, row.get("logs", {}), row.get("traces", {})):
                if "head_sampling_rate" in detail:
                    detail["head_sampling_rate"] = str(detail["head_sampling_rate"])
    if overflow:
        # Check the report budget without storing dozens of identical rows.
        declarations = dict(first=declarations[0], rows=len(declarations))
    return dict(rows=declarations, overflow=overflow, provider=providers, meters=meters, brief=seen,
                private=private, reads=[full_reads, brief_reads], prior=[snapshot(report), snapshot(brief)])


def measure(contract):
    with TemporaryDirectory() as path:
        root = Path(path).resolve()
        return {name: observe(root / name, FIXTURES[name]) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, target in contract["expected"].items():
        row, old = rows[name], baseline[name]
        provider = [dict(path=target["path"], line=1, kind="observability-settings")] if target else None
        overflow = contract["overflow"] if name == "capped" else None
        details = target["rows"] if target else None
        if not (row["rows"] == details and old["rows"] is None and row["overflow"] == overflow
                and row["private"] and row["reads"] == old["reads"] and row["prior"] == old["prior"]
                and row["provider"] == provider and row["brief"] == bool(target)
                and row["meters"] == (contract["meters"] if target else [])):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
