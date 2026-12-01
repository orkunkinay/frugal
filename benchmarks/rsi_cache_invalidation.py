"""Compare explicit full and selective invalidation against actual local responses."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cache_replay import replay_cache
from engine.data import as_json, load

SUITE = "cache-invalidation"
PROTOCOL = "rsi/cache-invalidation-protocol-v1.json"
HARNESS = "benchmarks/rsi_cache_invalidation.py"


def payload(key, revision):
    # Distinct content and size after each publication.
    return f"{key}:{revision}:".encode() + b"x" * (32 + key % 5 + revision)


def fixture(name):
    keys = list(range(30)) * 3
    changes = {30: [0], 60: [6]}
    if name.startswith("catalogue"):
        changes = {30: list(range(30)), 60: list(range(30))}
    elif name.startswith("cold"):
        keys = list(range(90))
    elif name == "first-request":
        changes = {0: [0], 30: [0, 6]}
    elif name == "absent-entry":
        changes = {30: [90], 60: [91]}
    elif name == "no-events":
        changes = {}
    events = []
    if name.endswith("-full"):
        events = [[index, None] for index in changes]
    else:
        events = [[index, key] for index, targets in changes.items() for key in targets]
    if name == "wrong-target":
        events = [[30, 1], [60, 7]]
    if name == "no-events":
        events = []
    if name == "duplicate-event":
        events = [[30, 0], [30, 0]]
    if name == "conflicting-event":
        events = [[30, 0], [30, None]]
    if name == "past-trace":
        events = [[len(keys), 0]]
    if name == "unsorted":
        events = [[60, 6], [30, 0]]
    if name == "raw-target":
        events = [[30, "raw-sensitive-key"]]
    revisions = {}
    requests = []
    for index, key in enumerate(keys):
        for target in changes.get(index, ()):
            revisions[target] = revisions.get(target, 0) + 1
        requests.append([key, len(payload(key, revisions.get(key, 0)))])
    return dict(version=1, strategy="lru", requests=requests, capacities=[0, 16, 30, 40], invalidations=events), changes


def reference(doc, changes):
    events = {}
    for index, target in doc["invalidations"]:
        events.setdefault(index, []).append(target)
    results, quality = [], []
    for capacity in doc["capacities"]:
        cached, order, revisions = {}, [], {}
        requests = origin_bytes = discarded = stale = 0
        served, fresh = hashlib.sha256(), hashlib.sha256()
        for index, (key, _) in enumerate(doc["requests"]):
            for changed in changes.get(index, ()):
                revisions[changed] = revisions.get(changed, 0) + 1
            for target in events.get(index, ()):
                removed = list(order) if target is None else [target] if target in cached else []
                for entry in removed:
                    order.remove(entry)
                    del cached[entry]
                    discarded += 1
            expected = payload(key, revisions.get(key, 0))
            if key in cached:
                response = cached[key]
                order.remove(key)
            else:
                response = expected
                requests += 1
                origin_bytes += len(response)
            cached[key] = response
            order.append(key)
            if len(order) > capacity:
                del cached[order.pop(0)]
            stale += response != expected
            served.update(response + b"\n")
            fresh.update(expected + b"\n")
        result = dict(capacity=capacity, origin_requests=requests, origin_bytes=origin_bytes,
                      known_origin_bytes=origin_bytes, unknown_origin_responses=0)
        if events:
            result["discarded_cached_entries"] = discarded
        results.append(result)
        quality.append(dict(stale=stale, output=served.hexdigest(), expected=fresh.hexdigest()))
    report = dict(version=1, kind="projected", strategy="lru", requests=len(doc["requests"]),
                  distinct_keys=len({row[0] for row in doc["requests"]}), capacities=results)
    if events:
        report["invalidations"] = len(doc["invalidations"])
    return report, quality


def evaluate(name, invalid, baseline):
    doc, changes = fixture(name)
    if baseline:
        expected, quality = (None, None) if invalid else reference(doc, changes)
        plain = {key: value for key, value in doc.items() if key != "invalidations"}
        unadjusted = replay_cache(plain)["capacities"][2]["origin_requests"]
        return dict(expected=expected, quality=quality, unadjusted_at_30=unadjusted)
    try:
        result = replay_cache(doc)
    except ValueError:
        result = None
    _, quality = (None, None) if invalid else reference(doc, changes)
    return dict(observed=result, quality=quality)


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
    rows = {name: evaluate(name, name in contract["invalid"], args.baseline_only)
            for name in contract["scenarios"]}
    passed = None
    if not args.baseline_only:
        prior = load(ROOT / f"rsi/evidence/{SUITE}-baseline.json")["rows"]
        passed = all(row["observed"] == prior[name]["expected"] and row["quality"] == prior[name]["quality"]
                     and (row["quality"] is None or all(
                         (item["stale"] > 0) == (item["output"] != item["expected"])
                         for item in row["quality"]))
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite=SUITE, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
