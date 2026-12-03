"""Compare verified manifest deltas with sending each complete catalog descriptor."""

from gzip import compress
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "shard-manifest-delta"
PROTOCOL = "rsi/shard-manifest-delta-protocol-v1.json"
HARNESS = "benchmarks/rsi_shard_manifest_delta.py"
SCOPE = "illustrative-public-catalog"


def encoded(value):
    return as_json(value, compact=True).encode("utf-8")


def manifest_hash(value):
    return sha256(encoded(value)).hexdigest()


def make_fixture(groups, updates, removals=0, additions=0, seed=614):
    rng = Random(seed)
    original = {f"collection-{index:03}": rng.randbytes(32).hex() for index in range(groups)}
    current = dict(original)
    for key in list(original)[:updates]:
        current[key] = rng.randbytes(32).hex()
    for key in list(original)[-removals:] if removals else ():
        del current[key]
    for index in range(additions):
        current[f"addition-{index:03}"] = rng.randbytes(32).hex()
    return (dict(scope=SCOPE, generation="catalog-1", groups=original),
            dict(scope=SCOPE, generation="catalog-2", groups=current))


def full_message(current):
    return dict(kind="full", manifest=current, target=manifest_hash(current))


def patch_message(retained, current):
    before, after = retained["groups"], current["groups"]
    changed = {key: value for key, value in after.items() if before.get(key) != value}
    changed.update({key: None for key in before.keys() - after.keys()})
    return dict(kind="delta", scope=current["scope"], base=manifest_hash(retained),
                target=manifest_hash(current), patch=dict(generation=current["generation"], groups=changed))


def body_bytes(message, use_gzip):
    data = encoded(message)
    return len(compress(data, compresslevel=6, mtime=0) if use_gzip else data)


def choose(retained, current, cached, enabled, use_gzip):
    full = full_message(current)
    if (not enabled or cached is None or cached["scope"] != current["scope"]
            or manifest_hash(cached) != manifest_hash(retained)):
        return full
    changed = patch_message(retained, current)
    return changed if body_bytes(changed, use_gzip) < body_bytes(full, use_gzip) else full


def reconstruct(message, cached, scope, target):
    if message["target"] != target:
        return None
    if message["kind"] == "full":
        candidate = message["manifest"]
    else:
        if (cached is None or message["scope"] != scope or cached["scope"] != scope
                or message["base"] != manifest_hash(cached)):
            return None
        data = dict(cached["groups"])
        for key, value in message["patch"]["groups"].items():
            if value is None:
                data.pop(key, None)
            else:
                data[key] = value
        candidate = dict(scope=scope, generation=message["patch"]["generation"], groups=data)
    return candidate if candidate["scope"] == scope and manifest_hash(candidate) == target else None


def exercise(settings, enabled):
    retained, current = make_fixture(*settings["counts"], seed=settings.get("seed", 614))
    cached = retained
    if settings.get("cold"):
        cached = None
    if settings.get("damaged_cache"):
        cached = dict(retained, generation="damaged-cache")
    expected_scope = "another-publication" if settings.get("different_scope") else SCOPE
    if expected_scope != current["scope"]:
        return dict(kind="denied", raw_bytes=0, sent_bytes=0, released=False,
                    cache_unchanged=True, verified_manifest=None)
    gzip = settings.get("gzip", False)
    original_cache = encoded(cached)
    message = choose(retained, current, cached, enabled, gzip)
    if settings.get("damaged_message"):
        if message["kind"] == "delta":
            message["patch"]["groups"].pop(next(iter(message["patch"]["groups"])))
        else:
            message = dict(message, manifest=dict(current, generation="damaged-message"))
    if settings.get("incorrect_pin"):
        message["base" if message["kind"] == "delta" else "target"] = "0" * 64
    resolved = reconstruct(message, cached, expected_scope, manifest_hash(current))
    return dict(kind=message["kind"], raw_bytes=body_bytes(message, False), sent_bytes=body_bytes(message, gzip),
                released=resolved == current, cache_unchanged=encoded(cached) == original_cache,
                verified_manifest=manifest_hash(resolved) if resolved is not None else None)


def generated(contract, enabled):
    rng = Random(993)
    experiments, matched, deltas, sent, full_total = [], 0, 0, 0, 0
    for trial in range(contract["trials"]):
        groups = rng.randrange(2, 45)
        updates = rng.randrange(groups + 1) if trial % 3 == 0 else rng.randrange(0, 3)
        counts = [groups, updates, rng.randrange(0, 2), rng.randrange(0, 3)]
        settings = dict(counts=counts, seed=rng.randrange(30000), gzip=bool(trial % 2), cold=trial % 9 == 0)
        row = exercise(settings, enabled)
        reference = exercise(settings, False)
        matched += row["released"] and row["cache_unchanged"] and row["verified_manifest"] == reference["verified_manifest"]
        deltas += row["kind"] == "delta"
        sent += row["sent_bytes"]
        full_total += reference["sent_bytes"]
        experiments.append(reference["verified_manifest"])
    return dict(trials=contract["trials"], matched=matched, deltas=deltas, sent_bytes=sent,
                full_total=full_total, target_oracle=manifest_hash(experiments))


def measure(contract):
    enabled = "--baseline-only" not in sys.argv
    rows = {name: exercise(settings, enabled) for name, settings in contract["cases"].items()}
    rows["generated"] = generated(contract, enabled)
    return rows


def compare(rows, baseline, contract):
    for name, (format_used, releases) in contract["expected"].items():
        row, prior = rows[name], baseline[name]
        if row["kind"] != format_used or row["released"] != releases or prior["released"] != releases:
            return False
        if not row["cache_unchanged"] or row["verified_manifest"] != prior["verified_manifest"]:
            return False
        if releases and ((row["sent_bytes"] < prior["sent_bytes"]) != (format_used == "delta")):
            return False
        if format_used == "denied" and (row["sent_bytes"] or prior["sent_bytes"]):
            return False
    after, before = rows["generated"], baseline["generated"]
    return (after["matched"] == before["matched"] == contract["trials"]
            and after["deltas"] >= contract["minimum_deltas"] and before["deltas"] == 0
            and after["target_oracle"] == before["target_oracle"]
            and after["full_total"] == before["full_total"] == before["sent_bytes"] > after["sent_bytes"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
