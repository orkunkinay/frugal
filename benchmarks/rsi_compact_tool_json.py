"""Measure compact CLI context with cached tokenizer vocabularies and matched JSON."""

import hashlib
from importlib.metadata import version
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, decode_json

SUITE = "compact-context-cli-json"
PROTOCOL = "rsi/compact-context-cli-protocol-v1.json"
HARNESS = "benchmarks/rsi_compact_tool_json.py"


def encoders(contract):
    import tiktoken

    if version("tiktoken") != contract["tokenizer_version"]:
        raise ValueError("install the pinned tokenizer for the optional replay")
    with patch("tiktoken.load.read_file", side_effect=ValueError("cache the pinned vocabularies first")):
        return {name: tiktoken.get_encoding(name).encode_ordinary for name in contract["encodings"]}


def fixture(directory):
    path = Path(directory)
    (path / "engine").symlink_to(ROOT / "engine", target_is_directory=True)
    (path / "scripts").mkdir()
    (path / "rsi").mkdir()
    for script in ("frugal.py", "rsi.py"):
        shutil.copyfile(ROOT / "scripts" / script, path / "scripts" / script)
    lessons = {"database-rows": dict(tags=["database", "bandwidth"], status="validated",
                  lesson="Pass only the columns used by each reader.", conditions="Keep rôle checks and exact row counts."),
               "polling": dict(tags=["traffic", "bandwidth"], status="validated",
                  lesson="Measure active-view requests and compare the same freshness budget.")}
    (path / "rsi/knowledge.json").write_text(as_json(dict(version=1, entries=lessons)), encoding="utf-8")
    empty, repo = path / "empty", path / "app"
    empty.mkdir()
    repo.mkdir()
    (repo / "package.json").write_text('{"dependencies":{"@supabase/supabase-js":"2.0.0"}}')
    for index in range(12):
        (repo / f"東京-{index:02d}.ts").write_text(
            "import { createClient } from '@supabase/supabase-js';\n"
            "const db = createClient(endpoint, credentials);\n"
            "export const load = () => db.from('records').select('*');\n", encoding="utf-8")
    trace = dict(version=1, scope="static-imports-batch", traces={})
    for name, rule in [("events.ts", "network-timer"), ("東京.ts", "wildcard-select")]:
        trace["traces"][name] = dict(version=1, scope="static-imports", entrypoint=name,
                                     services=[], findings=[dict(rule=rule)])
    path_to_trace = path / "trace.json"
    path_to_trace.write_text(as_json(trace))
    return empty, repo, path_to_trace


def metric(output, tokenizer):
    text = output.decode("ascii")
    data = decode_json(output)
    return dict(payload=hashlib.sha256(as_json(data).encode()).hexdigest(), bytes=len(output),
                tokens={name: len(encode(text)) for name, encode in tokenizer.items()},
                lines=len(text.splitlines()))


def invoke(path, command):
    return subprocess.run([sys.executable, *command], cwd=path, capture_output=True, timeout=10)


def measure(contract):
    tokenizer = encoders(contract)
    with TemporaryDirectory(prefix="frugal-compact-cli-") as folder:
        empty, repo, trace = fixture(folder)
        args = {
            "empty-scan": ["scripts/frugal.py", "scan", str(empty), "--brief", "3"],
            "brief-scan": ["scripts/frugal.py", "scan", str(repo), "--brief", "3"],
            "full-scan": ["scripts/frugal.py", "scan", str(repo), "--json"],
            "tag-lessons": ["scripts/rsi.py", "retrieve", "bandwidth", "--limit", "2"],
            "route-lessons": ["scripts/rsi.py", "retrieve", "--from-scan", str(trace), "--per-trace",
                              "--lesson-bytes", "650"],
        }
        rows = {}
        for name in contract["scenarios"]:
            command = args[name]
            default = invoke(folder, command)
            compact_command = [word for word in command if word != "--json"]
            compact = invoke(folder, [*compact_command, "--compact"])
            if default.returncode or default.stderr:
                raise ValueError("fixture command failed")
            dense = None
            if compact.returncode == 0 and not compact.stderr:
                dense = metric(compact.stdout, tokenizer)
            elif compact.returncode != 2 or b"unrecognized arguments: --compact" not in compact.stderr:
                raise ValueError("compact output failed unexpectedly")
            rows[name] = dict(default=metric(default.stdout, tokenizer), compact=dense)
    return rows


def compare(rows, baseline, contract):
    for name, row in rows.items():
        default, compact = row["default"], row["compact"]
        if default != baseline[name]["default"] or baseline[name]["compact"] is not None:
            return False
        if (compact["payload"] != default["payload"] or compact["lines"] != 1
                or compact["bytes"] >= default["bytes"] or any(
                    compact["tokens"][encoder] * 100 > default["tokens"][encoder] * contract["maximum_token_percent"]
                    for encoder in contract["encodings"])):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
