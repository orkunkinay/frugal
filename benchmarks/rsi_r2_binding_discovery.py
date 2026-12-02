"""Check local Wrangler R2 declaration evidence across formats and projects."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from engine import discovery

SUITE = "wrangler-r2-declaration-discovery"
PROTOCOL = "rsi/r2-binding-discovery-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_binding_discovery.py"
SERVICE = "cloudflare-r2"
PRIVATE = "PRIVATE_R2_BUCKET_REFERENCE"
JSON = f'{{"r2_buckets":[{{"binding":"ASSETS","bucket_name":"{PRIVATE}"}}]}}'
TOML = f'[[r2_buckets]]\nbinding = "ARCHIVE"\nbucket_name = "{PRIVATE}"\n'
FIXTURES = {
    "json": {"wrangler.json": JSON},
    "toml": {"wrangler.toml": TOML},
    "jsonc": {"wrangler.jsonc": ('{ "name": "workers://demo/*", // r2 comments\n'
                                '"r2_buckets" : [ { "binding": "DATA", }, ], /* comment */ }')},
    "env-json": {"subproject/wrangler.json": '{"env":{"staging":{"r2_buckets":[{"binding":"PREVIEW"}]}}}'},
    "env-toml": {"worker/wrangler.toml": "[[env.production.r2_buckets]]\nbinding = 'CONTENT'\n"},
    "escaped-key": {"wrangler.json": '{"\\u00722_buckets":[{"binding":"ASSETS"}]}'},
    "different-workers": {"media/wrangler.json": JSON, "jobs/wrangler.toml": 'name = "jobs"\n'},
    "ordinary": {"wrangler.json": '{"name":"ordinary","vars":{"MSG":"r2_buckets"}}'},
    "comment-only": {"wrangler.jsonc": '{/*"r2_buckets":[{"binding":"FAKE"}],*/"name":"ordinary"}'},
    "toml-comment": {"wrangler.toml": '# [[r2_buckets]]\nname = "ordinary"\n'},
    "wrong-nesting": {"wrangler.json": '{"vars":{"r2_buckets":[{"binding":"FAKE"}]}}'},
    "wrong-shape": {"wrangler.json": '{"r2_buckets":{"binding":"FAKE"}}'},
    "unbound": {"wrangler.jsonc": '{"r2_buckets":[{"bucket_name":"PRIVATE_R2_BUCKET_REFERENCE"}, {"binding":"   "}, null]}'},
    "unreadable-json": {"wrangler.jsonc": '{"r2_buckets":[{"binding":"FAKE"}]'},
    "unreadable-toml": {"wrangler.toml": "[[r2_buckets]]\nbinding = [\n"},
    "other-file": {"services.json": JSON},
    "sdk-only": {"package.json": '{"dependencies":{"@aws-sdk/client-s3":"1.0.0"}}'},
}


def digest(value):
    return sha256(as_json(value).encode()).hexdigest()


def candidate_signal_nodes(report):
    service = "service:" + SERVICE
    prefix = "meter:" + SERVICE + "/"
    return [item["id"] for item in report["graph"]["nodes"] if item["id"] == service or item["id"].startswith(prefix)]


def observe(root, files):
    for path, source in files.items():
        file = root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(source, encoding="utf-8")
    reader = discovery.read_source
    counts = []

    def read(path):
        counts.append(path.relative_to(root).as_posix())
        return reader(path)

    with patch("engine.discovery.read_source", new=read):
        all_ = discovery.scan(root)
        full_reads = sorted(counts)
        counts.clear()
        brief = discovery.scan(root, brief=2)
        brief_reads = sorted(counts)
    private = PRIVATE not in as_json(all_) and PRIVATE not in as_json(brief)
    provider = all_["providers"].pop(SERVICE, None)
    reported = SERVICE in brief["providers"]
    brief["providers"] = [name for name in brief["providers"] if name != SERVICE]
    related = set(candidate_signal_nodes(all_))
    all_["graph"]["nodes"] = [item for item in all_["graph"]["nodes"] if item["id"] not in related]
    edges = all_["graph"]["edges"]
    candidate = [edge for edge in edges if edge["source"] in related or edge["target"] in related]
    all_["graph"]["edges"] = [edge for edge in edges if edge not in candidate]
    return dict(evidence=provider, brief=reported, legacy=[digest(all_), digest(brief)],
                private=private, reads=[full_reads, brief_reads],
                meter_count=len([value for value in related if value.startswith("meter:")]),
                claims=sorted(edge["source"].removeprefix("file:") for edge in candidate if edge["target"] == "service:" + SERVICE))


def measure(contract):
    with TemporaryDirectory(prefix="frugal-wrangler-") as location:
        site = Path(location).resolve()
        return {name: observe(site / name, FIXTURES[name]) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        old = baseline[name]
        paths = contract["positive"].get(name, [])
        expected = [dict(path=path, line=1, kind="r2-binding") for path in paths] if paths else None
        if not (old["evidence"] is None and old["meter_count"] == 0 and row["evidence"] == expected
                and row["brief"] is bool(paths) and row["private"] is True and row["claims"] == paths
                and row["legacy"] == old["legacy"] and row["reads"] == old["reads"]
                and row["meter_count"] == (contract["meter_count"] if paths else 0)):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
