"""Verify R2 discovery from reviewed direct Python S3 configuration."""

import hashlib
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_r2_sdk_endpoint import ACCOUNT, HOST
from engine import discovery
from engine.data import as_json

SUITE = "cloudflare-r2-boto3-endpoint-evidence"
PROTOCOL = "rsi/r2-boto3-endpoint-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_boto3_endpoint.py"
INPUTS = ("benchmarks/rsi_r2_sdk_endpoint.py",)


def source(case):
    statement = f"storage = boto3.client('s3', endpoint_url='{HOST}', region_name='auto')"
    standard = "import boto3\n" + statement
    cases = {
        "quoted": standard,
        "keyword": "import boto3 as sdk\n" + f"storage: object = sdk.client(service_name='s3', endpoint_url='{HOST}')",
        "alias": "from boto3 import client as open_client\n" + f"storage = open_client('s3', endpoint_url='{HOST}')",
        "formatted": "import boto3\n" + 'storage = boto3.client("s3", endpoint_url=f"https://{settings.account}.eu.r2.cloudflarestorage.com")',
        "fedramp": standard.replace(".r2.", ".fedramp.r2."),
        "other-service": standard.replace("'s3',", "'sqs',"),
        "different-host": standard.replace(HOST, "https://s3.eu-west-1.amazonaws.com"),
        "unbound": statement,
        "relative": "from .boto3 import client\n" + f"storage = client('s3', endpoint_url='{HOST}')",
        "shadow": "import boto3\nboto3 = local_module\n" + statement,
        "patched": "import boto3\nboto3.client = replacement\n" + statement,
        "unknown-options": standard[:-1] + ", **settings)",
        "dynamic-endpoint": "import boto3\nstorage = boto3.client('s3', endpoint_url=config.endpoint)\n" + f"# {HOST}",
        "nested": "import boto3\ndef wrapped(boto3):\n    " + statement,
        "before-import": statement + "\nimport boto3",
        "invalid-js-style": standard.replace(ACCOUNT, "${ACCOUNT_ID}"),
        "spoofed-host": standard.replace(HOST, HOST + ".example.test"),
        "duplicate": standard[:-1] + ", endpoint_url='https://example.test')",
        "secret": standard[:-1] + ", aws_secret_access_key='private-value')",
    }
    return cases[case]


def evaluate(case):
    with TemporaryDirectory(prefix="frugal-r2-boto3-") as folder:
        root = Path(folder)
        (root / "storage.py").write_text(source(case), encoding="utf-8")
        with patch.object(discovery, "read_source", wraps=discovery.read_source) as reader, patch.object(
            discovery.ast, "parse", wraps=discovery.ast.parse
        ) as parser:
            full = discovery.scan(root)
            brief = discovery.scan(root, brief=3)
            counts = [reader.call_count, parser.call_count]
        private = all(value not in as_json([full, brief]) for value in (ACCOUNT, "private-value", HOST, "settings.account"))
        provider = full["providers"].pop("cloudflare-r2", [])
        edge = dict(source="file:storage.py", target="service:cloudflare-r2", relationship="s3-endpoint")
        graph_edge = edge in full["graph"]["edges"]
        providers = brief.pop("providers")
        fingerprint = hashlib.sha256(as_json([full["findings"], full["providers"], brief]).encode()).hexdigest()
    return dict(providers=providers, evidence=provider, counts=counts, private=private,
                graph_edge=graph_edge, ordinary=fingerprint)


def measure(contract):
    return {case: evaluate(case) for case in contract["scenarios"]}


def compare(rows, baseline, contract):
    for case, row in rows.items():
        old = baseline[case]
        if case in contract["positive"]:
            old = dict(old, providers=["cloudflare-r2"], graph_edge=True,
                       evidence=[dict(path="storage.py", line=2, kind="s3-endpoint")])
        if row != old or not row["private"] or row["counts"] != [2, 2]:
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
