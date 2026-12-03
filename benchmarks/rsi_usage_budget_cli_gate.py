"""Check the optional usage-bound budget gate through the actual command line."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_bounded_usage_quotes import cases, document, PROFILES, DATE
from engine.data import as_json

SUITE = "usage-bound-budget-cli-gate"
PROTOCOL = "rsi/usage-budget-cli-gate-protocol-v1.json"
HARNESS = "benchmarks/rsi_usage_budget_cli_gate.py"
INPUTS = ("benchmarks/rsi_bounded_usage_quotes.py",)


def fixture(name):
    if name in cases():
        return deepcopy(cases()[name])
    payload = document((3, 4, 2))
    payload.pop("budget")
    return payload, PROFILES, DATE


def call(path, book, as_of, *, gate):
    args = [sys.executable, str(ROOT / "scripts/frugal.py"), "quote-usage-bounds", str(path),
            "--pricing", str(book), "--as-of", as_of]
    if gate:
        args.append("--require-within")
    process = subprocess.run(args, cwd=ROOT, capture_output=True, timeout=10, check=False)
    parsed = json.loads(process.stdout) if process.stdout else None
    budget = parsed["budget"] if parsed is not None else None
    return dict(code=process.returncode, status=budget["status"] if budget else None,
                digest=sha256(process.stdout).hexdigest() if parsed is not None else None,
                missing_budget_message=b"declared budget" in process.stderr)


def measure(contract):
    rows = {}
    with TemporaryDirectory(prefix="frugal-bounded-budget-") as directory:
        path, book = (Path(directory) / name for name in ("measurement.json", "prices.json"))
        for name in contract["expected"]:
            report, profiles, as_of = fixture(name)
            path.write_text(as_json(report), encoding="utf-8")
            book.write_text(as_json(dict(version=1, profiles=profiles)), encoding="utf-8")
            rows[name] = dict(advisory=call(path, book, as_of, gate=False), enforce=call(path, book, as_of, gate=True))
    return rows


def compare(rows, before, contract):
    for name, (plain, expected, status) in contract["expected"].items():
        neutral, gated = rows[name]["advisory"], rows[name]["enforce"]
        if not (neutral == before[name]["advisory"] and neutral["code"] == plain and gated["code"] == expected
                and gated["status"] == status and before[name]["enforce"]["code"] == 2):
            return False
        if expected != 2 and (not gated["digest"] or gated["digest"] != neutral["digest"]):
            return False
        if expected == 2 and gated["digest"] is not None:
            return False
    return rows["missing-budget"]["enforce"]["missing_budget_message"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
