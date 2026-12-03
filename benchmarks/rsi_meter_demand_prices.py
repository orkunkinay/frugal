"""Compare exact priced demand ranges through the local catalog and CLI."""

from copy import deepcopy
from decimal import Decimal
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices
from engine.data import as_json, load

SUITE = "priced-meter-demand-ranges"
PROTOCOL = "rsi/meter-demand-price-protocol-v1.json"
HARNESS = "benchmarks/rsi_meter_demand_prices.py"
INDEX_STUDY = "rsi/evidence/d1-partial-index-tradeoff.json"
DATE = "2026-12-03"


def meter(unit="count", **settings):
    return dict(unit=unit, included=0, tiers=[dict(up_to=None, price=1)], **settings)


def profile(**meters):
    return dict(currency="USD", fixed=5, credit=6, retrieved=DATE, valid_days=60,
                sources=["https://example.invalid/fixtures"], meters=meters)


def usage(value, unit="count"):
    return dict(value=value, unit=unit)


def arm(slope=1, ancillary=0):
    return dict(coverage="complete", accounts={"main": "primary", "other": "primary"},
                variable_meter=dict(meter="main/variable", unit="count", offset=0, per_demand=slope),
                fixed_usage={"main/ancillary": usage(ancillary), "other/ancillary": usage(9)})


def document(before, after, last=10):
    return dict(version=1, scope="illustrative", currency="USD", demand=dict(unit="batch", first=0, last=last),
                baseline=before, candidate=after)


def index_model(stage):
    return dict(coverage="complete", accounts={"worker": "cloudflare-workers-paid",
                                                "inventory": "cloudflare-d1-storage-paid"},
                variable_meter=dict(meter="worker/d1_rows_read", unit="count",
                                    offset=25000000000 + stage["active_listing"]["reads"] * 100000,
                                    per_demand=stage["archive_listing"]["reads"]),
                fixed_usage={"worker/d1_rows_written": usage(50000000 + stage["archive_ingest"]["writes"] * 10000),
                             "inventory/d1_storage_gb_month": usage(
                                 str(5 + Decimal(stage["migration"]["bytes"]) / 10**9), "GB-month"),
                             "inventory/d1_databases": usage(1)})


def fixtures():
    credited = profile(variable=meter(credit_eligible=True), ancillary=meter(credit_eligible=True))
    packed = profile(variable=meter(), ancillary=meter(billing_increment=4))
    capped = profile(variable=dict(meter(), tiers=[dict(up_to=8, price=1)]), ancillary=meter())
    cases = {}
    for name in ("credit", "unknown-fixed", "partial", "wrong-unit", "overlap", "stale", "unpriced", "negative"):
        spec = document(arm(2, 4), arm(1, 8))
        target = spec["candidate"]["variable_meter"]
        if name == "unknown-fixed":
            spec["candidate"]["fixed_usage"]["main/ancillary"]["value"] = None
        elif name == "partial":
            spec["candidate"]["coverage"] = "partial"
        elif name == "wrong-unit":
            target["unit"] = "bytes"
        elif name == "overlap":
            spec["candidate"]["fixed_usage"]["main/variable"] = usage(0)
        elif name == "unpriced":
            target["meter"] = "main/unavailable"
        elif name == "negative":
            target["per_demand"] = -1
        cases[name] = spec, {"primary": credited}, "2027-03-01" if name == "stale" else DATE
    cases["rounded-fixed"] = document(arm(1, 1), arm(2, 0)), {"primary": dict(packed, credit=0)}, DATE
    cases["rounded-variable"] = (
        document(arm(), arm()), {"primary": dict(packed, meters=dict(packed["meters"], variable=meter(billing_increment=4)))}, DATE
    )
    cases["capped"] = document(arm(0, 4), arm(), 15), {"primary": dict(capped, credit=0)}, DATE
    pricing = prices(load(ROOT / "pricing/catalog.json"))
    index = load(ROOT / INDEX_STUDY)["rows"]["5"]
    d1 = document(index_model(index["full"]["stage"]), index_model(index["partial"]["stage"]), 10**12)
    cases["d1"] = d1, pricing, DATE
    cases["cli"] = deepcopy(d1), pricing, DATE
    return cases


def summary(output):
    return [output["kind"], output["currency"], output["as_of"],
            [[band["first"], band["last"], band["direction"]] for band in output["bands"]],
            [output["pricing"][side]["blockers"] for side in ("baseline", "candidate")],
            output["evaluations"],
            [all(q["sources"] and q["retrieved"] for q in output["pricing"][side]["accounts"].values())
             for side in ("baseline", "candidate")]]


def measure(contract):
    if not (ROOT / "engine/affine_crossover.py").is_file():
        return dict.fromkeys(contract["scenarios"])
    from engine.affine_crossover import compare_meter_demand

    rows = {}
    for name, (spec, rates, as_of) in fixtures().items():
        if name == "cli":
            with TemporaryDirectory() as directory:
                path = Path(directory) / "crossover.json"
                path.write_text(as_json(spec), encoding="utf-8")
                output = subprocess.check_output([sys.executable, str(ROOT / "scripts/frugal.py"),
                                                  "compare-meter-demand", str(path), "--as-of", as_of], timeout=15)
            rows[name] = summary(json.loads(output))
            continue
        before = as_json(spec)
        try:
            result = compare_meter_demand(spec, rates, as_of)
        except ValueError:
            rows[name] = "invalid"
        else:
            rows[name] = summary(result)
        if before != as_json(spec):
            raise ValueError("comparison mutated the request")
    return rows


def compare(rows, reference, contract):
    return (all(row is None for row in reference.values())
            and all(rows[name] == "invalid" if expected == "invalid" else
                    isinstance(rows[name], list) and len(rows[name]) == 7
                    and rows[name][:5] + rows[name][6:] == expected
                    and type(rows[name][5]) is int
                    and (rows[name][5] == 0 if any(expected[4]) else rows[name][5] > 0)
                    for name, expected in contract["expected"].items())
            and rows["d1"] == rows["cli"] and rows["d1"][5] <= contract["large_eval_limit"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=(INDEX_STUDY,))
