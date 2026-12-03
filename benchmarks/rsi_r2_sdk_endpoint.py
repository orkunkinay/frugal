"""Verify scoped static evidence for Cloudflare R2-compatible SDK endpoints."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json

SUITE = "cloudflare-r2-sdk-endpoint-evidence"
PROTOCOL = "rsi/r2-sdk-endpoint-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_sdk_endpoint.py"
ACCOUNT = "0123456789abcdef0123456789abcdef"
HOST = f"https://{ACCOUNT}.r2.cloudflarestorage.com"
FROM_SDK = "import { S3Client } from '@aws-sdk/client-s3';\n"


def sources(case):
    if case == "standard":
        return FROM_SDK + f'export const client = new S3Client({{endpoint: "{HOST}", region: "auto"}});'
    if case == "template":
        return FROM_SDK + "const client = new S3Client({region: 'auto', endpoint: `https://${process.env.SECRET_ACCOUNT}.r2.cloudflarestorage.com`});"
    if case == "aliased":
        return "import { S3Client as StoreClient, GetObjectCommand } from '@aws-sdk/client-s3';\n" + (
            f"const client = new StoreClient({{credentials: {{accessKeyId: 'secret-value', secretAccessKey: 'secret-value'}},\n"
            f"  endpoint: '{HOST.replace('.r2.', '.eu.r2.')}', region: 'auto'}});")
    if case in {"fedramp", "us", "other-jurisdiction"}:
        slug = {"fedramp": "fedramp", "us": "us", "other-jurisdiction": "elsewhere"}[case]
        return FROM_SDK + f"const client = new S3Client({{endpoint: '{HOST.replace('.r2.', '.' + slug + '.r2.')}'}});"
    if case == "property-string":
        return FROM_SDK + f"const client = new S3Client({{'endpoint': '{HOST}/'}});"
    if case == "spoofed-host":
        return FROM_SDK + f"const client = new S3Client({{endpoint: '{HOST}.example.test'}});"
    if case == "host-in-path":
        return FROM_SDK + f"const client = new S3Client({{endpoint: 'https://example.test/{HOST}'}});"
    if case == "generic-client":
        return "import { S3Client } from './local';\n" + f"const client = new S3Client({{endpoint: '{HOST}'}});"
    if case == "nested-options":
        return FROM_SDK + f"const client = new S3Client({{config: {{endpoint: '{HOST}'}}}});"
    if case == "shadowed":
        return FROM_SDK + f"function other(S3Client) {{ const client = new S3Client({{endpoint: '{HOST}'}}); }}"
    if case == "comment":
        return FROM_SDK + f"// const client = new S3Client({{endpoint: '{HOST}'}});"
    if case == "late-override":
        return FROM_SDK + f"const client = new S3Client({{endpoint: '{HOST}', ...custom}});"
    if case == "duplicate":
        return FROM_SDK + f"const client = new S3Client({{endpoint: '{HOST}', endpoint: 'https://example.test'}});"
    if case == "computed":
        return FROM_SDK + f"const client = new S3Client({{[field]: null, endpoint: '{HOST}'}});"
    if case == "non-value-import":
        return FROM_SDK.replace("{ S3Client }", "{ type S3Client }") + (
            f"const client = new S3Client({{endpoint: '{HOST}'}});")
    if case == "environment-only":
        return FROM_SDK + f"// {HOST}\nconst client = new S3Client({{endpoint: process.env.R2_ENDPOINT}});"
    return sources("standard")


def evaluate(name):
    with TemporaryDirectory(prefix="frugal-r2-sdk-") as folder:
        root = Path(folder)
        (root / "client.ts").write_text(sources(name), encoding="utf-8")
        if name == "mixed-binding":
            (root / "wrangler.json").write_text('{"r2_buckets":[{"binding":"ARCHIVE","bucket_name":"secret-value"}]}')
        if name == "focused":
            (root / "unrelated.ts").write_text(sources("standard"))
        base = "base" if name == "focused" else None
        with patch.object(discovery, "read_source", wraps=discovery.read_source) as reader, patch.object(
            discovery, "changed_paths", return_value={"client.ts"}
        ):
            report = discovery.scan(root, base, focus=bool(base))
            full_reads = [args[0].name for args, _ in reader.call_args_list]
            reader.reset_mock()
            brief = discovery.scan(root, base, focus=bool(base), brief=3)
            brief_reads = [args[0].name for args, _ in reader.call_args_list]
    kinds = report["providers"].get("cloudflare-r2", [])
    private = all(value not in as_json([report, brief]) for value in (ACCOUNT, "SECRET_ACCOUNT", "secret-value", HOST))
    edge = dict(source="file:client.ts", target="service:cloudflare-r2", relationship="s3-endpoint")
    return dict(signals=kinds, providers=brief["providers"], findings=report["findings"],
                full_reads=full_reads, brief_reads=brief_reads, private=private, graph_edge=edge in report["graph"]["edges"])


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, row in rows.items():
        old = baseline[name]
        line = contract["expected"].get(name)
        if line is None:
            if row != old:
                return False
            continue
        expected = [dict(path="client.ts", line=line, kind="s3-endpoint"), *old["signals"]]
        if row != dict(old, signals=expected, graph_edge=True,
                       providers=sorted(set(old["providers"]) | {"cloudflare-r2"})):
            return False
    return all(row["private"] for row in rows.values()) and baseline["standard"]["providers"] == ["object-storage"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
