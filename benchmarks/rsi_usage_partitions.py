"""Validate reviewed usage partitions through the price model and budget gate."""

from decimal import Decimal
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json, decode_json
from engine.usage_quotes import prepare_budget_reading_thresholds, quote_usage_bounds

SUITE = "reviewed-usage-partition-quotes"
PROTOCOL = "rsi/usage-partition-quote-protocol-v1.json"
HARNESS = "benchmarks/rsi_usage_partitions.py"
DATE = "2026-12-03"


def rate(price, eligible=True, per=1):
    return dict(unit="tokens", credit_eligible=eligible, tiers=[dict(price=price, up_to=None, per=per)])


def fixtures(name):
    profile = dict(currency="USD", fixed=7, credit=20, retrieved=DATE, valid_days=60,
                   sources=["Synthetic review fixture"], meters={
                       "a": rate(1), "b": rate(4), "c": rate(2), "d": rate(2, False), "e": rate(3, False),
                   })
    profiles = {"standard": profile}
    usage = {f"team/{meter}": dict(unit="tokens", value=None) for meter in ("a", "b")}
    bounds = {key: dict(low=0, high=60) for key in usage}
    group = dict(total=60, meters=list(usage))
    document = dict(version=1, kind="measured", scope="synthetic-month", source="Reviewed fixture", currency="USD",
                    coverage="complete", budget=230, accounts={"team": "standard"}, usage=usage,
                    usage_bounds=bounds, usage_partitions=[group])
    if name == "unbounded":
        bounds.clear()
    elif name == "missing-rate":
        profile["meters"].pop("b")
    elif name == "fee-missing":
        profile.pop("fixed")
    elif name == "separate-eligibility":
        for key, value in (("c", 10), ("d", None), ("e", None)):
            usage[f"team/{key}"] = dict(unit="tokens", value=value)
        document["usage_partitions"].append(dict(total=12, meters=["team/d", "team/e"]))
        document["budget"] = 303
    elif name == "mixed-rate":
        profile["meters"]["b"]["credit_eligible"] = False
    elif name == "rounded-rate":
        profile["meters"]["b"]["billing_increment"] = 8
    elif name == "known-member":
        usage["team/a"]["value"] = 30
        bounds.pop("team/a")
    elif name == "another-account":
        document["accounts"]["isolated"] = "standard"
        usage["isolated/c"] = dict(unit="tokens", value=15)
        document["budget"] = 244
    elif name == "partial":
        document.update(coverage="partial", budget=46)
    elif name == "incompatible-units":
        usage["team/b"]["unit"] = "bytes"
        profile["meters"]["b"]["unit"] = "bytes"
    elif name == "duplicate":
        document["usage_partitions"].append(dict(group))
    elif name == "undeclared":
        group["meters"][0] = "team/z"
    elif name == "cross-account":
        document["accounts"]["other"] = "standard"
        usage["other/b"] = dict(unit="tokens", value=60)
        group["meters"][1] = "other/b"
    elif name == "impossible":
        group["total"] = 121
    elif name == "fractional":
        bounds["team/b"]["low"] = "0.5"
    elif name == "ordinary":
        document.pop("usage_partitions")
    elif name == "rational-budget":
        group["total"] = 1
        profile.update(fixed=0, credit=0)
        profile["meters"].update(a=rate(1, per=3), b=rate(1, per=3))
        document["budget"] = "0." + "3" * 30
    return document, profiles, "2027-12-03" if name == "stale" else DATE


def compact(report):
    def display(value):
        if value is None:
            return None
        text = format(Decimal(value), "f")
        return text.rstrip("0").rstrip(".") if "." in text else text

    return dict(charges=[display(report["charges"][key]) for key in ("low", "high")], budget=report["budget"]["status"],
                partitions=report.get("usage_partitions"), missing=report["missing_upper"])


def evaluate(name):
    document, profiles, as_of = fixtures(name)
    try:
        result = compact(quote_usage_bounds(document, profiles, as_of))
    except ValueError:
        result = "invalid"
    if name == "cli":
        with TemporaryDirectory(prefix="frugal-partition-gate-") as folder:
            measurement, pricing = Path(folder) / "usage.json", Path(folder) / "profiles.json"
            measurement.write_text(as_json(document))
            pricing.write_text(as_json(dict(version=1, profiles=profiles)))
            argv = [sys.executable, str(ROOT / "scripts/frugal.py"), "quote-usage-bounds", str(measurement),
                    "--pricing", str(pricing), "--as-of", DATE]
            advice = subprocess.run(argv, capture_output=True, timeout=10, check=True)
            gate = subprocess.run([*argv, "--require-within"], capture_output=True, timeout=10)
        return [gate.returncode, compact(decode_json(gate.stdout)), advice.stdout == gate.stdout]
    if name == "threshold":
        try:
            prepare_budget_reading_thresholds(document, profiles, "team/a", 0, 60, as_of)
        except ValueError:
            return "invalid"
        return "available"
    return result


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (rows == contract["expected"] and rows["ordinary"] == baseline["ordinary"]
            and baseline["within"] == baseline["ordinary"] and baseline["cli"][0] == 1
            and baseline["threshold"] == "available")


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
