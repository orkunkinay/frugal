"""Check cost comparison under partially consumed account allowances."""

import argparse
from decimal import Decimal
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.comparison import compare_workloads, sweep_workloads
from engine.data import as_json, load

PROTOCOL = "rsi/shared-allowance-protocol-v1.json"
HARNESS = "benchmarks/rsi_shared_allowance.py"
AS_OF = "2026-11-30"


def fixture(name):
    def term(key, unit, expression):
        return dict(meter="db/" + key, unit=unit, expression=expression, source="frozen workload")

    def model(usage):
        return dict(version=1, currency="USD", scope="shared-org-cycle", workload="catalog", coverage="complete",
                    accounts={"db": "example"}, terms=[term("egress", "GB", str(usage)), term("requests", "count", "100")])

    before, after = model(80), model(40)
    profile = dict(fixed=25, currency="USD", retrieved=AS_OF, sources=["synthetic tariff"], meters={
        "egress": dict(unit="GB", included=250, tiers=[dict(up_to=None, price=".09")]),
        "requests": dict(unit="count", included=500, tiers=[dict(up_to=None, price=".01")])})
    background = dict(version=1, scope="shared-org-cycle", evidence="assumed", source="hypothetical other workloads",
                      usage={"db/egress": {"unit": "GB", "value": 230}})
    if name == "scope-mismatch":
        background["scope"] = "different-cycle"
    if name == "account-mismatch":
        after["accounts"]["db"] = "different-price-profile"
    if name == "unit-mismatch":
        background["usage"]["db/egress"]["unit"] = "MB"
    if name == "unknown-background":
        background["usage"]["db/egress"]["value"] = None
    if name in {"shared-demand-meter", "demand-mismatch"}:
        background["usage"]["db/requests"] = {"unit": "count", "value": 200}
        if name == "demand-mismatch":
            after["terms"][-1]["expression"] = "101"
    if name == "missing-app-meter":
        after["terms"].pop(0)
        after["required_meters"] = {"db/egress": "GB"}
    if name == "sweep":
        after["terms"][0]["expression"] = "volume"
        after["variables"] = {"volume": {"value": 40, "evidence": "assumed", "source": "frozen workload"}}
    return before, after, {"example": profile, "different-price-profile": profile}, background


def evaluate(name, baseline_only):
    before, after, profiles, shared = fixture(name)
    options = {} if baseline_only or name == "standalone" else {"shared_usage": shared}
    try:
        if name == "sweep":
            result = sweep_workloads(before, after, profiles, "db/requests", "volume", [20, 40, 80], AS_OF, **options)
            return dict(deltas=[item["delta"] for item in result["points"]], ties=result["ties"],
                        records_background="shared_usage" in result)
        report = compare_workloads(before, after, profiles, "db/requests", AS_OF, **options)
    except ValueError:
        return {"error": True}
    row = report["scenarios"]["expected"]
    return dict(delta=row["delta"], baseline=row["baseline"]["total"], candidate=row["candidate"]["total"],
                app_demand=row["demand"]["db/requests"]["value"],
                account_requests=row["meters"]["db/requests"]["candidate"]["value"],
                records_background="shared_usage" in report,
                digest=hashlib.sha256(as_json(report).encode()).hexdigest())


def expected(name):
    if name in {"scope-mismatch", "account-mismatch", "unit-mismatch", "demand-mismatch"}:
        return {"error": True}
    if name == "sweep":
        return dict(deltas=[Decimal("-5.40"), Decimal("-3.60"), Decimal("0.00")], ties=[Decimal("80")],
                    records_background=True)
    output = dict(delta=Decimal("-3.60"), baseline=Decimal("30.40"), candidate=Decimal("26.80"),
                  app_demand=Decimal(100), account_requests=Decimal(100), records_background=True)
    if name == "standalone":
        output.update(delta=Decimal("0.00"), baseline=Decimal("25.00"), candidate=Decimal("25.00"),
                      records_background=False)
    if name == "unknown-background":
        output.update(delta=None, baseline=None, candidate=None)
    if name == "missing-app-meter":
        output.update(delta=None, candidate=None)
    if name == "shared-demand-meter":
        output["account_requests"] = Decimal(300)
    return output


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
    names = load(ROOT / PROTOCOL)["suites"]["shared-allowance"]["scenarios"]
    started = perf_counter()
    rows = {name: dict(expected=expected(name), observed=evaluate(name, args.baseline_only)) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/shared-allowance-baseline.json")["rows"]
        passed = all(all(row["observed"].get(field) == value for field, value in row["expected"].items())
                     and (name != "standalone" or row["observed"]["digest"] == baseline[name]["observed"]["digest"])
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite="shared-allowance", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
