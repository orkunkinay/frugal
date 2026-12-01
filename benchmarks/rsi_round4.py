"""Frozen cache and billing-feed experiments using local synthetic inputs."""

import argparse
from collections import OrderedDict
from datetime import date, timedelta
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.measurement import forecast

PROTOCOL = "rsi/round4-protocol-v1.json"
HARNESS = "benchmarks/rsi_round4.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


class TTLCache:
    def __init__(self, capacity, ttl):
        self.capacity, self.ttl = capacity, ttl
        self.entries = OrderedDict()

    def get(self, key, stamp, fetch):
        if key in self.entries and stamp - self.entries[key][0] < self.ttl:
            self.entries.move_to_end(key)
            return self.entries[key][1]
        value = fetch()
        self.entries[key] = (stamp, value)
        self.entries.move_to_end(key)
        if len(self.entries) > self.capacity:
            self.entries.popitem(last=False)
        return value


def replay(name, mode):
    capacity = 16
    if mode == "revision":
        from benchmarks.fixtures.revision_cache import RevisionCache
        cache = RevisionCache(capacity)
    elif mode == "ttl":
        cache = TTLCache(capacity, 20)
    else:
        cache = None
    origin_reads = revision_reads = peak = 0
    truth, responses = [], []
    versions = {}
    for index in range(400):
        tenant = index % 2
        listing = index if name == "cold" else (index // 2) % 8
        key = tenant, listing
        if index % 17 == 0 or name == "churn":
            versions[key] = versions.get(key, 0) + 1
        if index % 23 == 0:
            # The independent request boundary rejects a mismatched principal.
            truth.append(None)
            responses.append(None)
            continue
        current = versions.get(key, 0)

        def fetch():
            nonlocal origin_reads
            origin_reads += 1
            return tenant, listing, current

        truth.append((tenant, listing, current))
        if mode == "revision":
            revision_reads += 1
            responses.append(cache.get(key, current, fetch))
        elif mode == "ttl":
            responses.append(cache.get(key, index, fetch))
        else:
            responses.append(fetch())
        if cache is not None:
            peak = max(peak, len(cache.entries))
    return dict(mismatches=sum(a != b for a, b in zip(responses, truth)),
                origin_reads=origin_reads, revision_reads=revision_reads, peak_entries=peak)


def reuse(cases, baseline_only):
    output = {}
    for name in cases:
        direct, ttl = replay(name, "direct"), replay(name, "ttl")
        row = dict(direct=direct, ttl=ttl)
        if not baseline_only:
            candidate = replay(name, "revision")
            row["revision"] = candidate
            row["reads_with_remote_revision"] = candidate["origin_reads"] + candidate["revision_reads"]
            row["passes"] = (candidate["mismatches"] == direct["mismatches"] == 0
                             and candidate["peak_entries"] <= 16
                             and candidate["revision_reads"] == direct["origin_reads"]
                             and (candidate["origin_reads"] < direct["origin_reads"] if name == "warm"
                                  else candidate["origin_reads"] == direct["origin_reads"]))
        output[name] = row
    return output


def late_fixture(name):
    start = date(2026, 11, 1)
    rates = [100] * 3 + [0] * 4
    points = []
    for day in range(1, 8):
        point = dict(through=(start + timedelta(days=day)).isoformat(),
                     usage={"transfer": {"unit": "MB", "value": sum(rates[:day])}})
        if name == "no-complete-points" or (name == "provisional-zero" and day > 3):
            point["complete"] = False
        points.append(point)
    return dict(version=1, source="synthetic", scope="laboratory", start=start.isoformat(),
                end=(start + timedelta(days=10)).isoformat(), points=points)


def latency(cases, baseline_only):
    expected = {
        "provisional-zero": dict(rate=100, complete_through="2026-11-04", provisional=4),
        "verified-zero": dict(rate=0, complete_through="2026-11-08", provisional=0),
        "no-complete-points": dict(rejected=True),
    }
    output = {}
    for name in cases:
        series = late_fixture(name)
        old = forecast(dict(series, points=[{key: value for key, value in point.items() if key != "complete"}
                                            for point in series["points"]]))
        row = dict(baseline_rate=old["meters"]["transfer"]["rate_per_day"]["expected"], expected=expected[name])
        if not baseline_only:
            try:
                report = forecast(series)
                row["observed"] = dict(rate=report["meters"]["transfer"]["rate_per_day"]["expected"],
                                       complete_through=report["cycle"]["complete_through"].isoformat(),
                                       provisional=report["cycle"].get("provisional_points", 0))
            except ValueError as error:
                if "at least one complete snapshot" not in str(error):
                    raise
                row["observed"] = dict(rejected=True)
            row["passes"] = row["observed"] == expected[name]
        output[name] = row
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("revision-reuse", "measurement-latency"))
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(pinned)
    cases = load(ROOT / PROTOCOL)["suites"][args.suite]["scenarios"]
    started = perf_counter()
    run = reuse if args.suite == "revision-reuse" else latency
    rows = run(cases, args.baseline_only)
    print(as_json(dict(version=1, suite=args.suite, protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))))


if __name__ == "__main__":
    main()
