"""Count duplicate charges behind provider-atomic conditional writes."""

from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from threading import Barrier, Lock
from time import perf_counter_ns
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import git, run
from engine.cost import prices, quote
from engine.data import as_json, decode_json

SUITE = "r2-conditional-publish-attempt-cost"
PROTOCOL = "rsi/r2-publish-contention-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_publish_contention.py"
INPUTS = ("benchmarks/fixtures/concurrent_revision.py",)
BODY = b"Current authorized index"


class LocalBucket:
    def __init__(self, existing):
        self.objects = dict(existing)
        self.counts = dict(puts=0, heads=0, committed=0, conflicts=0)
        self.lock = Lock()

    def put_if_absent(self, key, body):
        with self.lock:
            self.counts["puts"] += 1
            if key in self.objects:
                self.counts["conflicts"] += 1
                return False
            self.objects[key] = body
            self.counts["committed"] += 1
            return True

    def head(self, key):
        with self.lock:
            self.counts["heads"] += 1
            return sha256(self.objects[key]).hexdigest()


def jobs(name):
    result = []
    seeded = {(0, 1): BODY} if name in {"preexisting", "payload-conflict"} else {}
    for index in range(16):
        scope = index % 2 if name == "two-scopes" else 0
        version = index + 1 if name == "unique" else 1
        worker = index % 4 if name == "partitioned" else 0
        allowed = name != "denied" or index < 8
        payload = ((b"Conflicting version bytes" if index >= 8 else BODY) if name == "payload-conflict"
                   else BODY + b" in another scope" if scope else BODY)
        result.append(((scope, version), worker, allowed, payload))
    return result, seeded


def projected(profiles, counts, assumptions):
    repeat, occupied = assumptions["scale"], assumptions["existing_class_b"]
    usage = {"store/standard_class_a": dict(unit="count", value=counts["puts"] * repeat),
             "store/standard_class_b": dict(unit="count", value=counts["heads"] * repeat + occupied)}
    bill = quote(profiles, {"store": "cloudflare-r2"}, usage, "USD", "2026-12-02")
    return str(bill["modeled_total"])


def observe(name, profiles, assumptions, candidate=None):
    workload, seeded = jobs(name)
    bucket = LocalBucket(seeded)
    gate = Barrier(len(workload))
    reuse = candidate({job[1] for job in workload}) if candidate else None

    def dispatch(job):
        key, worker, allowed, body = job
        gate.wait(timeout=5)
        if not allowed:
            return "denied", None
        expected = sha256(body).hexdigest()

        def verify_write():
            if bucket.put_if_absent(key, body) or bucket.head(key) == expected:
                return "ready", expected
            return "content-conflict", None

        return reuse(worker, key, expected, verify_write) if reuse else verify_write()

    started = perf_counter_ns()
    with ThreadPoolExecutor(max_workers=len(workload)) as executor:
        responses = list(executor.map(dispatch, workload))
    elapsed = perf_counter_ns() - started
    expected = [("denied", None) if not allowed else
                ("content-conflict", None) if key in seeded and seeded[key] != body else
                ("ready", sha256(body).hexdigest()) for key, _, allowed, body in workload]
    records = sorted([scope, version, sha256(value).hexdigest()] for (scope, version), value in bucket.objects.items())
    return dict(matches=responses == expected, responses=sha256(as_json(responses).encode()).hexdigest(),
                objects=sha256(as_json(records).encode()).hexdigest(), count=len(records),
                counts=bucket.counts, usd=projected(profiles, bucket.counts, assumptions),
                denied=sum(status == "denied" for status, _ in responses),
                divergent=sum(status == "content-conflict" for status, _ in responses),
                elapsed_ns=elapsed)


def measure(contract):
    try:
        from benchmarks.fixtures.r2_publish_contention import coalesce_publications
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.r2_publish_contention":
            raise
        coalesce_publications = None
    profiles = prices(decode_json(git(ROOT, "show", f"{contract['price_revision']}:pricing/catalog.json")))
    rows = {}
    for name in contract["scenarios"]:
        assumptions = contract["projection"].get(name, {"scale": 1, "existing_class_b": 0})
        rows[name] = dict(direct=observe(name, profiles, assumptions),
                          coalesced=observe(name, profiles, assumptions, coalesce_publications)
                          if coalesce_publications else None)
    return rows


def compare(rows, baseline, contract):
    for name, pair in rows.items():
        direct, coalesced = pair["direct"], pair["coalesced"]
        if not (baseline[name]["coalesced"] is None
                and all(value == baseline[name]["direct"][key] for key, value in direct.items() if key != "elapsed_ns")
                and direct["matches"] is coalesced["matches"] is True
                and all(direct[field] == coalesced[field] for field in contract["parity"])
                and [[arm["counts"][key] for key in contract["metrics"]] for arm in (direct, coalesced)]
                == contract["work"][name]
                and [arm["usd"] for arm in (direct, coalesced)] == contract["usd"][name]
                and all(arm["elapsed_ns"] > 0 for arm in (direct, coalesced))):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
