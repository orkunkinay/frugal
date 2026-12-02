"""Find declarative queue usage and its applicable lesson without new reads."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_metered_lesson_scope import knowledge
from benchmarks.rsi_wrangler_observability import snapshot
from engine.data import as_json
from engine import discovery
from scripts.rsi import retrieve_from_scan

SUITE = "wrangler-queue-declaration-evidence"
PROTOCOL = "rsi/wrangler-queue-discovery-protocol-v1.json"
HARNESS = "benchmarks/rsi_wrangler_queue_discovery.py"
INPUTS = ("benchmarks/rsi_metered_lesson_scope.py", "benchmarks/rsi_wrangler_observability.py")
PRIVATE = "PRIVATE_QUEUE_REFERENCE"
SERVICE = "cloudflare-queues"
PRODUCER = {"queue": PRIVATE, "binding": PRIVATE}
CONSUMER = {"queue": PRIVATE}


FIXTURES = {
    "producer": {"wrangler.json": as_json({"queues": {"producers": [PRODUCER]}})},
    "consumer": {"wrangler.toml": (
        f'[[queues.consumers]]\nqueue = "{PRIVATE}"\nmax_batch_size = 12\nmax_batch_timeout = 3\n'
        f'max_retries = 7\ndead_letter_queue = "{PRIVATE}"\n'
    )},
    "mixed": {"worker/wrangler.jsonc": (
        '{"queues":{"producers":[{"queue":"PRIVATE_QUEUE_REFERENCE","binding":"PRIVATE_QUEUE_REFERENCE",},]},'
        '"observability":{"enabled":true}, "r2_buckets":[{"binding":"DATA"}],'
        '"env":{"PRIVATE_QUEUE_REFERENCE":{"queues":{"consumers":[{"queue":"PRIVATE_QUEUE_REFERENCE",'
        '"max_retries":0,},],},},},}'
    )},
    "defaults-unresolved": {"wrangler.json": as_json({"queues": {"consumers": [CONSUMER]}})},
    "invalid-limits": {"wrangler.json": as_json({"queues": {"consumers": [dict(
        CONSUMER, max_batch_size=0, max_batch_timeout=True, max_retries=101, dead_letter_queue=" "
    )]}})},
    "cap-consumers": {"wrangler.json": as_json({"queues": {"consumers": [
        dict(CONSUMER, max_retries=number) for number in range(12)
    ]}})},
    "cap-scopes": {"wrangler.toml": "".join(
        f'[[env.{PRIVATE}_{index}.queues.producers]]\nqueue="{PRIVATE}"\nbinding="{PRIVATE}"\n'
        for index in range(70)
    )},
    "distinct-files": {"a/wrangler.json": as_json({"queues":{"producers":[PRODUCER]}}),
                       "b/wrangler.json": as_json({"queues":{"consumers":[CONSUMER]}})},
    "wrong-shape": {"wrangler.json": '{"queues":{"producers":[{"queue":"PRIVATE_QUEUE_REFERENCE"}],'
                                    '"consumers":[{"queue":" "}]}}'},
    "nested-only": {"wrangler.json": as_json({"vars": {"queues": {"producers": [PRODUCER]}}})},
    "commented": {"wrangler.jsonc": '{/*"queues":{"consumers":[{"queue":"PRIVATE_QUEUE_REFERENCE"}]}*/ "name":"worker"}'},
    "alternate-file": {"other.json": as_json({"queues": {"producers": [PRODUCER]}})},
    "bare": {"wrangler.toml": 'name = "worker"\n'},
}


def inspect(folder, files):
    for name, contents in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents, encoding="utf-8")
    paths = []
    loader = discovery.read_source

    def record(path):
        paths.append(path.relative_to(folder).as_posix())
        return loader(path)

    with patch.object(discovery, "read_source", side_effect=record):
        full = discovery.scan(folder)
        full_reads = sorted(paths)
        paths.clear()
        brief = discovery.scan(folder, brief=1)
        brief_reads = sorted(paths)
    private = PRIVATE not in as_json(full) and PRIVATE not in as_json(brief)
    picked = retrieve_from_scan(knowledge(), brief, (), 1)["lessons"]
    detail = full.pop("cloudflare_queues", None)
    omitted = full.pop("cloudflare_queues_omitted", None)
    if omitted:
        detail = dict(first=detail[0], rows=len(detail))
    providers = full["providers"].pop(SERVICE, None)
    is_brief = SERVICE in brief["providers"]
    if is_brief:
        brief["providers"].remove(SERVICE)
    graph = full["graph"]
    meters = [node["id"] for node in graph["nodes"] if node["id"].startswith("meter:" + SERVICE + "/")]
    nodes = {*meters, "service:" + SERVICE}
    graph["nodes"] = [node for node in graph["nodes"] if node["id"] not in nodes]
    graph["edges"] = [edge for edge in graph["edges"] if edge["source"] not in nodes and edge["target"] not in nodes]
    return dict(detail=detail, omitted=omitted, provider=providers, brief=is_brief, private=private,
                meters=meters, selected=[item["id"] for item in picked], reads=[full_reads, brief_reads],
                existing=[snapshot(full), snapshot(brief)])


def measure(contract):
    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        return {name: inspect(root / name, FIXTURES[name]) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, target in contract["expected"].items():
        row, old = rows[name], baseline[name]
        paths = target["paths"] if target else []
        providers = [dict(path=path, kind="queue-declaration", line=1) for path in paths] or None
        if not (old["detail"] is None and row["detail"] == (target["detail"] if target else None)
                and row["omitted"] == (target.get("omitted") if target else None)
                and row["provider"] == providers and row["brief"] == bool(target)
                and row["meters"] == (contract["meters"] if target else [])
                and row["selected"] == (target.get("selected", ["d-queue"]) if target else old["selected"])
                and row["reads"] == old["reads"] and row["existing"] == old["existing"]
                and row["private"]):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
