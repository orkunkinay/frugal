"""Verify two-period resource-rate accounting under changes in workload mix."""

import argparse
import hashlib
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load

SUITE = "traffic-mix-decomposition"
PROTOCOL = "rsi/traffic-mix-protocol-v1.json"
HARNESS = "benchmarks/rsi_traffic_mix.py"


def sample(day, rows):
    start = f"2026-01-{day:02d}T00:00:00Z"
    end = f"2026-01-{day + 1:02d}T00:00:00Z"
    return dict(window=dict(start=start, end=end), scope="local-storefront", classification="work-types-v1",
                unit="bytes", coverage="complete", totals=dict(requests=sum(requests for requests, _ in rows.values()),
                                                               usage=sum(usage for _, usage in rows.values())),
                classes={name: dict(requests=requests, usage=usage) for name, (requests, usage) in rows.items()})


def fixture(name):
    before = sample(1, dict(simple=(80, 160), filtered=(20, 200)))
    after = sample(2, dict(simple=(20, 40), filtered=(80, 800)))
    if name == "pure-intensity":
        after = sample(2, dict(simple=(160, 160), filtered=(40, 200)))
    elif name == "simpson":
        after = sample(2, dict(simple=(20, 20), filtered=(80, 720)))
    elif name == "interaction":
        after = sample(2, dict(simple=(20, 20), filtered=(80, 640)))
    elif name == "fractional":
        before = sample(1, dict(simple=(3, 1), filtered=(4, 4)))
        after = sample(2, dict(simple=(4, 2), filtered=(5, 5)))
    elif name == "inactive":
        before["classes"]["future"] = after["classes"]["future"] = dict(requests=0, usage=0)
    elif name == "new-class":
        after = sample(2, dict(simple=(20, 40), filtered=(80, 800), extra=(10, 500)))
    elif name == "zero-project":
        before = sample(1, dict(simple=(0, 0), filtered=(0, 0)))
    elif name == "missing":
        after["classes"]["filtered"]["usage"] = None
    elif name == "partial":
        after["coverage"] = "partial"
    elif name == "unreconciled":
        after["totals"]["usage"] += 1
    elif name == "different-classification":
        after["classification"] = "work-types-v2"
    elif name == "overlap":
        after["window"]["start"] = "2026-01-01T12:00:00Z"
    elif name == "zero-request-usage":
        before = sample(1, dict(simple=(80, 160), filtered=(20, 200), extra=(0, 5)))
    elif name == "too-many":
        after = sample(2, {f"group-{i}": (1, 1) for i in range(65)})
    return dict(version=1, baseline=before, candidate=after)


def crude(document):
    def rate(sample):
        totals = sample["totals"]
        return None if not totals["requests"] else Fraction(1000 * totals["usage"], totals["requests"])

    baseline, candidate = (rate(document[key]) for key in ("baseline", "candidate"))
    return None if None in (baseline, candidate) else str(candidate - baseline)


def measure(document, candidate):
    baseline = crude(document)
    if candidate is None:
        return dict(crude=baseline)
    try:
        result = candidate(document)
    except ValueError as problem:
        return dict(crude=baseline, error=str(problem))
    if result["status"] != "comparable":
        assert result["status"] == "unknown" and not result.get("components") and not result.get("classes")
        return dict(crude=baseline, blockers=result["blockers"])
    assert result["kind"] == "observability" and result["per_requests"] == 1000
    amounts = [result["components"][name]["exact"] for name in ("overall", "mix", "within_class")]
    split = [sum((Fraction(row[name]["exact"]) for row in result["classes"]), Fraction())
             for name in ("mix", "within_class")]
    assert sum(split) == Fraction(amounts[0]) and list(map(str, split)) == amounts[1:]
    return dict(crude=baseline, components=amounts)


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", f"{args.anchor}^{{commit}}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            parser.error(f"{path} differs from the frozen experiment")
        digest.update(pinned)
    contract = load(ROOT / PROTOCOL)["suites"][SUITE]
    candidate = None
    if not args.baseline_only:
        from engine.mix import decompose_traffic_mix

        candidate = decompose_traffic_mix
    started = perf_counter()
    rows = {name: measure(fixture(name), candidate) for name in contract["scenarios"]}
    passed = None
    if candidate is not None:
        baseline = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["crude"] == baseline[key]["crude"]
                     and row.get("components") == contract["components"].get(key)
                     and row.get("blockers") == contract["blocked"].get(key)
                     and row.get("error") == contract["errors"].get(key)
                     and ("components" not in row or row["components"][0] == row["crude"])
                     for key, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
