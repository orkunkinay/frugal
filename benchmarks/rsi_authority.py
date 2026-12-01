"""Evaluate a batch revision check without deploying cache infrastructure."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.revision_cache import RevisionCache
from engine.data import as_json, load

PROTOCOL = "rsi/authority-protocol-v1.json"
HARNESS = "benchmarks/rsi_authority.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def replay(case, mode):
    cache = RevisionCache(32)
    if mode == "batch":
        from benchmarks.fixtures.batch_revision import read_batch
    versions = {}
    counts = dict(origin=0, authority=0, direct_fallback=0, wrong=0, peak=0)
    for batch in range(30):
        tenant = batch % 2
        keys = [(tenant, (batch * 8 + idx) if case == "cold" else idx % 4) for idx in range(8)]
        unique = set(keys)
        if case == "authority-failures":
            for key in unique:
                versions[key] = versions.get(key, 0) + 1

        def fetch(key, version=None):
            counts["origin"] += 1
            if mode == "batch" and version is None:
                counts["direct_fallback"] += 1
            return key, versions.get(key, 0) if version is None else version

        def authority(requested):
            counts["authority"] += 1
            if case == "authority-failures" and batch % 3 == 0:
                return None
            if case == "authority-failures" and batch % 3 == 1:
                return 4, {key: versions[key] - 1 for key in requested}
            return 0, {key: versions.get(key, 0) for key in requested}

        truth = [(key, versions.get(key, 0)) for key in keys]
        if mode == "batch":
            found = read_batch(keys, cache, authority, fetch, max_age=2)
        elif mode == "individual":
            found = []
            for key in keys:
                response = authority((key,))
                if response is None or response[0] > 2:
                    found.append(fetch(key))
                else:
                    version = response[1][key]
                    found.append(cache.get(key, version, lambda: fetch(key, version)))
        else:
            found = [fetch(key) for key in keys]
        counts["wrong"] += sum(a != b for a, b in zip(found, truth)) + abs(len(found) - len(truth))
        counts["peak"] = max(counts["peak"], len(cache.entries))
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS, "benchmarks/fixtures/revision_cache.py"):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        if path in (PROTOCOL, HARNESS):
            digest.update(pinned)
    cases = load(ROOT / PROTOCOL)["suites"]["bounded-authority"]["scenarios"]
    started = perf_counter()
    output = {}
    expected_origin = {"warm": 8, "cold": 240, "authority-failures": 200}
    for name in cases:
        row = dict(direct=replay(name, "direct"), individual=replay(name, "individual"),
                   expected_origin=expected_origin[name], expected_authority=30,
                   expected_fallback=160 if name == "authority-failures" else 0)
        if not args.baseline_only:
            candidate = row["candidate"] = replay(name, "batch")
            row["reads_at_equal_unit_cost"] = candidate["origin"] + candidate["authority"]
            row["passes"] = (candidate["wrong"] == 0 and candidate["peak"] <= 32
                             and candidate["origin"] == row["expected_origin"]
                             and candidate["authority"] == row["expected_authority"]
                             and candidate["direct_fallback"] == row["expected_fallback"])
        output[name] = row
    print(as_json(dict(version=1, suite="bounded-authority", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=output,
                       passed=None if args.baseline_only else all(row["passes"] for row in output.values()))))


if __name__ == "__main__":
    main()
