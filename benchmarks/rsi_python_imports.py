"""Check Python relative import evidence in static service traces."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine import discovery
from engine.data import as_json, load
from engine.trace import trace

PROTOCOL = "rsi/python-import-protocol-v1.json"
HARNESS = "benchmarks/rsi_python_imports.py"
ROOT_WORKER = "job/workers/sync.py"
PACKAGE_WORKER = "job/workers/package.py"
SHADOW_WORKER = "job/workers/shadow.py"
OUTSIDE_WORKER = "job/workers/outside.py"
TARGETS = {
    "relative-worker": (ROOT_WORKER, {"postgres": [ROOT_WORKER, "job/workers/reader.py"],
                                     "supabase": [ROOT_WORKER, "job/billing.py"]}),
    "relative-package": (PACKAGE_WORKER, {"ai-api": [PACKAGE_WORKER, "job/pkg/plugins.py"]}),
    "shadowed-provider": (SHADOW_WORKER, {}),
    "outside-root": (OUTSIDE_WORKER, {}),
}


def fixture(directory):
    root = directory / "repo"
    sources = {
        ROOT_WORKER: "from .reader import rows\nfrom ..billing import summarize\n",
        PACKAGE_WORKER: "from ..pkg import plugins\n",
        SHADOW_WORKER: "from . import supabase\n",
        OUTSIDE_WORKER: "from ....private import send\n",
        "job/workers/reader.py": "import psycopg\nfrom . import sync\n",
        "job/workers/supabase.py": "def read_from_disk():\n    return []\n",
        "job/billing.py": "import supabase\n",
        "job/pkg/__init__.py": "",
        "job/pkg/plugins.py": "from anthropic import Anthropic\n",
        "job/__init__.py": "",
        "job/workers/__init__.py": "",
    }
    for name, text in sources.items():
        output = root / name
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text)
    (directory / "private.py").write_text("import stripe\n")
    return root


def evaluate(name, report, reads):
    filename, expected = TARGETS[name]
    result = trace(report, filename)
    return dict(observed={key: item["via"] for key, item in result["services"].items()},
                expected=expected, reads=reads, findings=len(report["findings"]),
                providers=sorted(report["providers"]), truncated=result["truncated"])


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["python-relative-imports"]["scenarios"]
    started = perf_counter()
    with TemporaryDirectory() as directory:
        root = fixture(Path(directory))
        with patch("engine.discovery.read_source", wraps=discovery.read_source) as instrument:
            report = discovery.scan(root)
        rows = {name: evaluate(name, report, instrument.call_count) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/python-relative-imports-baseline.json")["rows"]
        passed = all(row["observed"] == row["expected"]
                     and all(row[field] == baseline[name][field] for field in ("reads", "findings", "providers", "truncated"))
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite="python-relative-imports", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
