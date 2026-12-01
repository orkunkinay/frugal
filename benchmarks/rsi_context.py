#!/usr/bin/env python3
"""Evaluate a compact machine-readable handoff against the full scan report."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine import discovery
from engine.data import as_json


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def evaluate(path, limit, baseline_only, ratio):
    full = discovery.scan(path)
    row = dict(full_json_bytes=len(as_json(full).encode()), full_findings=len(full["findings"]))
    if baseline_only:
        return row
    brief = discovery.brief_scan(full, limit)
    essentials = ("path", "line", "rule", "confidence", "impact", "evidence")
    prefix = [{key: item[key] for key in essentials} for item in full["findings"][:limit]]
    quality = (brief["findings"] == prefix
               and brief["providers"] == sorted(full["providers"])
               and all(brief[key] == full[key] for key in ("scope", "files", "skipped", "truncated"))
               and brief["finding_count"] == len(full["findings"])
               and brief["omitted"] == len(full["findings"]) - len(prefix))
    row.update(candidate_json_bytes=len(as_json(brief).encode()), quality_passed=quality)
    row["passes"] = quality and row["candidate_json_bytes"] <= row["full_json_bytes"] * ratio
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    revision = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    protocol_path = "rsi/context-protocol-v1.json"
    for path in (protocol_path, "benchmarks/rsi_context.py"):
        pinned = git("show", f"{revision}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from the pinned revision")
        digest.update(pinned)
    contract = json.loads((ROOT / protocol_path).read_bytes())["suites"]["context"]
    started = perf_counter()
    with TemporaryDirectory(prefix="frugal-context-") as directory:
        root = Path(directory)
        synthetic = root / "synthetic"
        synthetic.mkdir()
        for i in range(100):
            (synthetic / f"module-{i}.ts").write_text(
                "import client from '@supabase/supabase-js';\nclient.from('x').select('*');\n")
        paths = {"generated-layers": synthetic}
        for name in ("node", "unfamiliar"):
            prefix = f"benchmarks/fixtures/{name}/"
            paths[name] = root / name
            for entry in git("ls-tree", "-r", "--name-only", revision, "--", prefix).decode().splitlines():
                target = paths[name] / entry.removeprefix(prefix)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(git("show", f"{revision}:{entry}"))
        rows = {name: evaluate(paths[name], contract["limit"], args.baseline_only,
                               float(contract["max_ratio"])) for name in contract["scenarios"]}
    print(as_json(dict(version=1, protocol_anchor=revision, protocol_digest=digest.hexdigest(),
                       suite="context", candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000),
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()),
                       rows=rows)))


if __name__ == "__main__":
    main()
