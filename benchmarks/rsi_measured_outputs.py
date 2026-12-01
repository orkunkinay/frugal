"""Gate matched resource measurements against independent replay content."""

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

from engine.data import as_json, load

SUITE = "measured-output-match"
PROTOCOL = "rsi/measured-outputs-protocol-v1.json"
HARNESS = "benchmarks/rsi_measured_outputs.py"
# Stable response hashes from the local full-clear, targeted and wrong-target replay.
FRESH = "76de0541549982be80add6403361d03e2f4dec0af2f478de67c1b38d95494fba"
STALE = "1ed6cefe20f6413fd0852ed69771d2d2240b1c06049ed4f24b73dbd4a51627cf"


def evaluate(name):
    def measured(reads, digest):
        return dict(version=1, scope="catalog", source="local replay", workload="traffic-v1",
                    usage={"origin": dict(unit="count", value=reads)},
                    output_sha256={"responses": digest})

    rule = dict(id="reads", unit="count", metric="origin", op="max", limit=35)
    policy = dict(version=1, scope="catalog", constraints=[rule], match_outputs=["responses"])
    baseline = measured(90, FRESH)
    candidate = measured(32, STALE if name in {"stale", "not-overrideable"} else FRESH)
    if name == "missing-output":
        candidate.pop("output_sha256")
    if name == "null-output":
        candidate["output_sha256"]["responses"] = None
    if name == "different-extra":
        baseline["output_sha256"]["trace"] = FRESH
        candidate["output_sha256"]["trace"] = STALE
    if name == "bad-digest":
        candidate["output_sha256"]["responses"] = "unsafe replay data"
    if name == "duplicate-names":
        policy["match_outputs"] *= 2
    if name == "legacy-policy":
        policy.pop("match_outputs")
    if name == "not-overrideable":
        rule["limit"] = 31
        policy["exceptions"] = {"reads": dict(reason="bounded fixture", approval="review",
                                             expires="2026-12-01", bound=32)}
    if name == "projected":
        candidate = baseline = dict(version=1, scope="catalog", workload="traffic-v1", currency="USD",
                                    accounts={"web": "fixture"}, terms=[], metrics={"origin": {
                                        "unit": "count", "expression": "32"}})
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        for filename, document in (("policy.json", policy), ("candidate.json", candidate), ("baseline.json", baseline)):
            (root / filename).write_text(as_json(document))
        options = [] if name == "missing-baseline" else ["--baseline", str(root / "baseline.json")]
        executable = [sys.executable, str(ROOT / "scripts/frugal.py"), "check", str(root / "policy.json"),
                      str(root / "candidate.json"), "--kind", "projected" if name == "projected" else "measured",
                      "--as-of", "2026-12-01", *options]
        result = subprocess.run(executable, capture_output=True, text=True, timeout=10)
    report = json.loads(result.stdout) if result.stdout else {}
    signals = report.pop("output_match", None)
    report.pop("pass", None)
    return dict(code=result.returncode, signals=signals,
                numeric_status=report.get("checks", [{}])[0].get("status"),
                unchanged_digest=hashlib.sha256(as_json(report).encode()).hexdigest(),
                leaked=any(value in result.stdout + result.stderr for value in (FRESH, STALE, "unsafe replay data")))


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
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    started = perf_counter()
    rows = {name: evaluate(name) for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["code"] == contract["codes"][key] and row["leaked"] is False
                     and row["signals"] == contract["matches"].get(key)
                     and (row["code"] == 2 or row["unchanged_digest"] == baseline[key]["unchanged_digest"])
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
