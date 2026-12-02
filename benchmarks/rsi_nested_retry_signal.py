"""Measure a bounded Python scan for recognized SDK calls inside app retries."""

from hashlib import sha256
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from textwrap import indent
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine import discovery
from engine.data import as_json

SUITE = "python-nested-model-retry-signal"
PROTOCOL = "rsi/nested-retry-signal-protocol-v1.json"
HARNESS = "benchmarks/rsi_nested_retry_signal.py"
RULE = "nested-model-retry"
PRIVATE = "PRIVATE_RETRY_FIXTURE_BODY"


def source(name):
    preface = "from openai import OpenAI, APIConnectionError\nsdk = OpenAI()"
    loop = "for _ in range(3):"
    function = "def generate():"
    call = f'sdk.responses.create(input="{PRIVATE}")'
    handler, action = "except APIConnectionError:", "continue"
    if name == "qualified":
        preface = "import openai as provider\nsdk = provider.OpenAI(max_retries=4)"
        handler = "except provider.APIStatusError:"
        call = f'sdk.chat.completions.create(input="{PRIVATE}")'
    elif name == "anthropic":
        preface = "from anthropic import AsyncAnthropic as Builder, APIConnectionError as Retryable\nsdk = Builder()"
        function = "async def generate():"
        handler, action = "except Retryable:", "pass"
        call = f'await sdk.messages.create(input="{PRIVATE}")'
    elif name == "infinite":
        loop = "while True:"
        handler = "except (ValueError, APIConnectionError):"
    elif name == "descending":
        loop = "for _ in range(4, 1, -1):"
        handler = "except Exception:"
    elif name == "untyped":
        handler = "except:"
    elif name in {"override-on", "override-off", "override-unknown"}:
        retries = {"override-on": 2, "override-off": 0, "override-unknown": "setting"}[name]
        starting = 0 if name == "override-on" else 2
        preface = preface.replace("OpenAI()", f"OpenAI(max_retries={starting})")
        call = call.replace("sdk.", f"sdk.with_options(max_retries={retries}).")
    elif name in {"sdk-off", "sdk-unknown", "sdk-kwargs", "sdk-invalid"}:
        argument = {"sdk-off": "max_retries=0", "sdk-unknown": "max_retries=setting",
                    "sdk-kwargs": "**options", "sdk-invalid": "max_retries=True"}[name]
        preface = preface.replace("OpenAI()", f"OpenAI({argument})")
    elif name == "factory-shadow":
        preface += "\nOpenAI = replacement"
    elif name == "receiver-shadow":
        function = "def generate(sdk):"
    elif name == "range-shadow":
        preface += "\nrange = alternative"
    elif name == "wildcard":
        preface += "\nfrom settings import *"
    elif name == "module-patched":
        preface = "import openai as provider\nprovider.OpenAI = replacement\nsdk = provider.OpenAI()"
        handler = "except provider.APIConnectionError:"
    elif name == "client-patched":
        preface += "\nsdk.responses = custom_responses"
    elif name == "error-shadow":
        preface += "\nAPIConnectionError = ValueError"
    elif name == "wrong-provider":
        call = call.replace(".responses.", ".messages.")
    elif name == "fake-provider":
        preface = preface.replace("from openai", "from local_module")
    elif name == "different-receiver":
        call = call.replace("sdk.", "cache.")
    elif name == "single":
        loop = "for _ in range(1):"
    elif name == "range-unknown":
        loop = "for _ in range(limit):"
    elif name == "different-error":
        handler = "except ValueError:"
    elif name == "returns-fallback":
        action = "return 'fallback'"
    elif name == "raises":
        action = "raise"
    elif name == "breaks":
        action = "break"
    if name == "batch":
        content = f"{loop}\n    values.append({call})"
    elif name == "direct":
        content = f"return {call}"
    else:
        content = f"{loop}\n    try:\n        return {call}\n    {handler}\n        {action}"
    if name == "finally":
        content += "\n    finally:\n        return None"
    return f"{preface}\n\n{function}\n{indent(content, '    ')}\n"


def measure(contract):
    with TemporaryDirectory(prefix="frugal-static-model-retry-") as directory:
        root = Path(directory)
        lines = {}
        for name in contract["scenarios"]:
            if name == "summary":
                continue
            code = source(name)
            compile(code, f"{name}.py", "exec")
            (root / f"{name}.py").write_text(code)
            lines[name] = next(index for index, line in enumerate(code.splitlines(), 1) if PRIVATE in line)
        with patch.object(discovery, "read_source", wraps=discovery.read_source) as read:
            report = discovery.scan(root)
        measured = {name: {"line": line, "added": [], "legacy": []} for name, line in lines.items()}
        for finding in report["findings"]:
            name = Path(finding["path"]).stem
            target = measured[name]
            if finding["rule"] == RULE:
                target["added"].append(finding["line"])
            else:
                target["legacy"].append(finding)
        for row in measured.values():
            row["legacy"] = sha256(as_json(row["legacy"]).encode()).hexdigest()
        measured["summary"] = dict(private=PRIVATE not in as_json(report), reads=read.call_count, truncated=report["truncated"])
        return measured


def compare(rows, baseline, contract):
    summary = rows["summary"]
    return (summary == baseline["summary"] and summary["private"] is True and summary["truncated"] is False
            and all(old["added"] == [] and old["legacy"] == rows[name]["legacy"]
                    and rows[name]["added"] == ([old["line"]] if name in contract["positive"] else [])
                    for name, old in baseline.items() if name != "summary"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
