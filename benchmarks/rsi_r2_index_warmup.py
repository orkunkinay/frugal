"""Measure delayed publication of versioned R2 list indexes."""

from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.r2_listing_index import versioned_index
from benchmarks.frozen import git, run
from benchmarks.rsi_r2_listing_economics import fixtures, observe
from engine.cost import prices
from engine.data import decode_json

SUITE = "r2-list-index-demand-warmup"
PROTOCOL = "rsi/r2-index-warmup-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_index_warmup.py"
INPUTS = ("benchmarks/rsi_r2_listing_economics.py", "benchmarks/fixtures/r2_listing_index.py")


def measure(contract):
    try:
        from benchmarks.fixtures.r2_index_warmup import DemandIndex
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.r2_index_warmup":
            raise
        DemandIndex = None
    profiles = prices(decode_json(git(ROOT, "show", f"{contract['price_revision']}:pricing/catalog.json")))
    public = ("read", "public", True)
    workloads = fixtures() | {"only-one": [public], "only-two": [public, public],
                              "scope-eviction": [public, public, ("read", "restricted", True), public]}
    rows = {}
    for name in contract["scenarios"]:
        events = workloads[name]
        assumptions, page = contract["projection"][name], contract["page"]
        direct = observe(events, profiles, assumptions, page)
        eager = observe(events, profiles, assumptions, page, versioned_index)
        lazy, hints = None, None
        if DemandIndex is not None:
            controller = DemandIndex(contract["threshold"], contract["capacity"].get(name, 2))
            lazy = observe(events, profiles, assumptions, page, controller)
            hints = [controller.peak_scopes, controller.evictions]
        rows[name] = dict(direct=direct, eager=eager, delayed=lazy, metadata=hints)
    return rows


def compare(rows, baseline, contract):
    for name, row in rows.items():
        direct, eager, delayed = (row[key] for key in ("direct", "eager", "delayed"))
        if baseline[name] != dict(direct=direct, eager=eager, delayed=None, metadata=None):
            return False
        if not (delayed["exact"] is eager["exact"] is direct["exact"] is True
                and all(delayed[field] == eager[field] == direct[field] for field in ("read_requests", "denied", "fingerprint"))
                and delayed["counts"]["write"] == eager["counts"]["write"] == direct["counts"]["write"]
                and [delayed["counts"][key] for key in ("list", "index_put", "index_get")] == contract["work"][name]
                and row["metadata"] == contract["metadata"][name]
                and [Decimal(branch["projected"]["usd"]) for branch in (direct, eager, delayed)]
                == list(map(Decimal, contract["price"][name]))):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
