"""Replay immutable queue pointers against overwrite, expiry and scope changes."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "queue-pointer-lifetime-contract"
PROTOCOL = "rsi/queue-pointer-contract-protocol-v1.json"
HARNESS = "benchmarks/rsi_queue_pointer_contract.py"


@dataclass(frozen=True)
class Object:
    payload: bytes
    digest: str
    expires: int | None
    immutable: bool


class Store:
    def __init__(self):
        self.keys = {}
        self.versions = {}
        self.reads = self.checked_bytes = 0

    def put(self, owner, key, payload, expires, *, immutable=True):
        digest = sha256(payload).hexdigest()
        obj = Object(payload, digest, expires, immutable)
        self.keys[owner, key] = obj
        self.versions[owner, key, digest] = obj
        return obj

    def fetch(self, owner, key, now, *, version=None):
        self.reads += 1
        obj = (self.keys.get((owner, key)) if version is None else self.versions.get((owner, key, version)))
        if obj is None or obj.expires is not None and now >= obj.expires:
            return None
        return obj.payload

    def verify(self, payload, expected):
        self.checked_bytes += len(payload)
        return sha256(payload).hexdigest() == expected


def naive_prepare(owner, key, initial, until):
    return owner, key


def naive_resolve(ref, owner, now, store):
    return store.fetch(owner, ref[1], now)


def printable(value):
    return value.decode() if isinstance(value, bytes) else value


def run_case(mode, candidate, *, seed=None):
    initial, revised = (b"original", b"changed") if seed is None else seed
    durable = mode != "mutable"
    ends = 9 if mode == "short" else None if mode == "unknown-lifetime" else 20
    store = Store()
    obj = store.put("tenant-a", "item", initial, ends, immutable=durable)
    if candidate:
        prepare, resolve = candidate
    else:
        prepare, resolve = naive_prepare, naive_resolve
    reference = prepare("tenant-a", "item", obj, 20)
    if mode == "scope":
        store.put("tenant-b", "item", b"unrelated", 30)
    if mode in {"overwrite", "retry", "short", "mutable", "unknown-lifetime"}:
        next_end = 9 if mode == "short" else 100
        store.put("tenant-a", "item", revised, next_end)
    if mode == "wrong-object":
        store.versions["tenant-a", "item", obj.digest] = Object(revised, obj.digest, 20, True)
    if mode == "lost-version":
        del store.versions["tenant-a", "item", obj.digest]
    timeline = {
        "overwrite": [("tenant-a", 1)],
        "retry": [("tenant-a", 1), ("tenant-a", 19)],
        "short": [("tenant-a", 15)],
        "unknown-lifetime": [("tenant-a", 15)],
        "mutable": [("tenant-a", 5)],
        "scope": [("tenant-b", 3), ("tenant-a", 4)],
        "deadline": [("tenant-a", 19), ("tenant-a", 20)],
        "wrong-object": [("tenant-a", 5)],
    }.get(mode, [("tenant-a", 2)])
    observed = [printable(resolve(reference, owner, now, store)) for owner, now in timeline]
    return dict(received=observed, reads=store.reads, checked_bytes=store.checked_bytes)


def generated(trials, candidate):
    rng = Random(999124)
    exact = avoided_reads = wrong_naive = 0
    targets = []
    for _ in range(trials):
        mode = rng.choice(("overwrite", "short", "scope", "deadline", "retry", "mutable", "unknown-lifetime", "clean"))
        original = f"first-{rng.randrange(100000)}"
        revised = f"second-{rng.randrange(100000)}"
        expected = {
            "scope": ["denied", original],
            "deadline": [original, "expired"],
            "retry": [original, original],
        }.get(mode, [original])
        targets.append([mode, expected])
        seed = original.encode(), revised.encode()
        bad = run_case(mode, None, seed=seed)
        wrong_naive += bad["received"] != expected
        if candidate is not None:
            result = run_case(mode, candidate, seed=seed)
            exact += result["received"] == expected
            avoided_reads += result["reads"] < bad["reads"]
    return dict(cases=trials, exact=exact, naive_violations=wrong_naive, avoided_reads=avoided_reads,
                targets=sha256(as_json(targets).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.queue_pointer_contract import prepare, resolve
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.queue_pointer_contract":
            raise
        candidate = None
    else:
        candidate = prepare, resolve
    rows = {key: dict(mutable=run_case(key, None), guarded=run_case(key, candidate) if candidate else None)
            for key in contract["expected"]}
    rows["seeded"] = generated(contract["trials"], candidate)
    return rows


def compare(rows, baseline, contract):
    row, old = rows["seeded"], baseline["seeded"]
    return (all(rows[name]["guarded"] == expected and baseline[name]["guarded"] is None
                and rows[name]["mutable"] == baseline[name]["mutable"]
                for name, expected in contract["expected"].items())
            and row["cases"] == row["exact"] == contract["trials"] and old["exact"] == 0
            and row["targets"] == old["targets"] and row["naive_violations"] == old["naive_violations"]
            and row["naive_violations"] >= contract["minimum_violations"]
            and row["avoided_reads"] >= contract["minimum_avoided_reads"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
