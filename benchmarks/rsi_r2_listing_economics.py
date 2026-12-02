"""Compare list-on-read with a versioned R2 index under matched access and demand."""

from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.cost import prices, quote
from engine.data import as_json, load

SUITE = "r2-versioned-list-index-economics"
PROTOCOL = "rsi/r2-listing-economics-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_listing_economics.py"


def public_keys():
    return {"public": {f"item-{index}" for index in range(8)}, "restricted": {"private-item"}}


class BucketFixture:
    def __init__(self, page):
        self.keys = public_keys()
        self.revisions = dict(public=0, restricted=0)
        self.index = {}
        self.cap = page
        self.counts = dict(list=0, write=0, index_put=0, index_get=0, peak_index_bytes=0)

    def list_current(self, scope):
        keys = sorted(self.keys[scope])
        self.counts["list"] += max(1, (len(keys) + self.cap - 1) // self.cap)
        return keys

    def update(self, scope, add, remove):
        self.keys[scope].update(add)
        self.keys[scope].difference_update(remove)
        self.revisions[scope] += 1
        self.counts["write"] += 1

    def write_index(self, scope):
        self.counts["index_put"] += 1
        document = dict(version=self.revisions[scope], items=sorted(self.keys[scope]))
        self.index[scope] = json.dumps(document, separators=(",", ":")).encode()
        self.counts["peak_index_bytes"] = max(self.counts["peak_index_bytes"], sum(map(len, self.index.values())))

    def fetch_index(self, scope):
        self.counts["index_get"] += 1
        return self.index.get(scope)


def fixtures():
    read = ("read", "public", True)
    return {
        "read-heavy": [read] * 20,
        "inside-allowances": [read] * 20,
        "update-heavy": [("update", "public", [f"new-{i}"], [f"item-{i % 8}"], True) for i in range(12)] + [read],
        "stale-refresh": [read, ("update", "public", ["new"], ["item-1"], False), read],
        "changed-and-current": [read, ("update", "public", ["new"], ["item-1"], True), read],
        "denied": [("read", "restricted", False)],
    }


def month(profiles, counts, setup):
    scale, baseline_storage = setup["scale"], Decimal(setup["base_gb_month"])
    index_storage = Decimal(counts["peak_index_bytes"] * scale) / Decimal(10**9)
    class_a = scale * (counts["list"] + counts["write"] + counts["index_put"])
    class_b = scale * counts["index_get"]
    meters = {
        "storage/standard_class_a": dict(unit="count", value=class_a),
        "storage/standard_class_b": dict(unit="count", value=class_b),
        "storage/standard_storage_gb_month": dict(unit="GB-month", value=baseline_storage + index_storage),
    }
    estimate = quote(profiles, {"storage": "cloudflare-r2"}, meters, "USD", "2026-12-02")
    return dict(class_a=class_a, class_b=class_b, index_gb_month=str(index_storage), usd=str(estimate["modeled_total"]))


def observe(events, profiles, setup, page, strategy=None):
    bucket = BucketFixture(page)
    if strategy:
        strategy.publish(bucket, "public")
    replies = []
    expected = public_keys()
    exact = True
    denied = seen = fallback = 0
    for kind, scope, *payload in events:
        if kind == "update":
            add, remove, publishes = payload
            bucket.update(scope, add, remove)
            expected[scope] = expected[scope].union(add).difference(remove)
            if strategy and publishes:
                strategy.publish(bucket, scope)
            continue
        seen += 1
        allowed, = payload
        if not allowed:
            denied += 1
            replies.append([403, None])
            continue
        if strategy:
            result, direct = strategy.read(bucket, scope)
            fallback += direct
        else:
            result = bucket.list_current(scope)
        exact &= result == sorted(expected[scope])
        replies.append([200, result])
    return dict(exact=exact, read_requests=seen, denied=denied, fallback=fallback, counts=bucket.counts,
                fingerprint=sha256(as_json(replies).encode()).hexdigest(), projected=month(profiles, bucket.counts, setup))


def measure(contract):
    try:
        from benchmarks.fixtures.r2_listing_index import versioned_index
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.r2_listing_index":
            raise
        versioned_index = None
    profiles = prices(load(ROOT / "pricing/catalog.json"))
    return {name: dict(direct=observe(events, profiles, contract["projection"][name], contract["page"]),
                       indexed=observe(events, profiles, contract["projection"][name], contract["page"], versioned_index)
                       if versioned_index else None) for name, events in fixtures().items()}


def compare(rows, baseline, contract):
    for name, pair in rows.items():
        direct, indexed = pair["direct"], pair["indexed"]
        if baseline[name] != {"direct": direct, "indexed": None}:
            return False
        if not (direct["exact"] is indexed["exact"] is True
                and all(direct[field] == indexed[field] for field in ("read_requests", "denied", "fingerprint"))
                and direct["counts"]["write"] == indexed["counts"]["write"]
                and [direct["counts"]["list"], indexed["counts"]["list"], indexed["counts"]["index_put"],
                     indexed["counts"]["index_get"], indexed["fallback"]] == contract["work"][name]
                and [Decimal(direct["projected"]["usd"]), Decimal(indexed["projected"]["usd"])]
                == list(map(Decimal, contract["price"][name]))):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
