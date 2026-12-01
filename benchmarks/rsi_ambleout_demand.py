"""Re-evaluate Ambleout serving comparisons using archived request counts."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.run import AS_OF, ambleout
from engine.cost import prices
from engine.data import as_json, load

PROTOCOL = "rsi/ambleout-demand-protocol-v1.json"
HARNESS = "benchmarks/rsi_ambleout_demand.py"
ARCHIVE = "benchmarks/fixtures/ambleout/replay.json"
UNMATCHED = "crawler that obeys robots.txt"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS, ARCHIVE):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol, runner or archive differs from its anchor")
        if path != ARCHIVE:
            digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["ambleout-demand"]["scenarios"]
    started = perf_counter()
    catalog = prices(load(ROOT / "pricing/catalog.json"))
    archived = load(ROOT / ARCHIVE)["variants"]
    report = ambleout(catalog)["replay"]
    rows = {}
    passed = None if args.baseline_only else True
    for name in names:
        before, after = (archived[key][name] for key in ("baseline", "current"))
        result = report[name]
        assert result["before"] == before and result["after"] == after
        status = "unmatched-workload" if name == UNMATCHED else "pass"
        row = dict(requests=[before["requests"], after["requests"]],
                   absolute=[result["before_policy"], result["after_policy"]],
                   expected_status=status,
                   observed_status=result.get("origin_regression", {}).get("status"))
        if not args.baseline_only:
            passed &= row["observed_status"] == status and row["absolute"] == [False, True]
        rows[name] = row
    print(as_json(dict(version=1, suite="ambleout-demand", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
