"""Compare private publisher transports under a bounded authorization pool."""

from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "realtime-private-authorization-pool"
PROTOCOL = "rsi/private-publisher-pool-protocol-v1.json"
HARNESS = "benchmarks/rsi_private_publisher_pool.py"
COMPLETE = dict(reviewed=True, arrivals=((0, (1, 2, 3, 4, 5, 6, 7, 8)), (0, (8,)), (0, (12,))),
                slots=1, check_ticks=2, deadline=3, shared_connections=499, shared_messages=0,
                viewers=2, global_order=False)


def fixture(name):
    workload = dict(COMPLETE)
    if name == "strict-order":
        workload.update(arrivals=((0, (1, 2, 3, 4, 5, 6, 7, 8)), (0, (4,)), (0, (12,))), global_order=True)
    if name in {"sparse", "all-rest-cheaper"}:
        workload.update(arrivals=((0, (0,)), (3, (3,)), (6, (6,))),
                        shared_connections=498 if name == "sparse" else 500)
    if name == "authorization-unknown":
        workload["reviewed"] = False
    if name == "spare":
        workload["shared_connections"] = 0
    if name == "too-slow":
        workload["deadline"] = 0
    if name == "high-volume":
        workload.update(arrivals=((0, (5, 6, 7, 8, 9, 10)), (0, (9, 10, 11, 12)), (0, (12,))),
                        shared_connections=0, shared_messages=4999990)
    return workload


def reference(workload, selected):
    connected = set(selected)
    events, auth = [], []
    for worker, (joined, sends) in enumerate(workload["arrivals"]):
        if worker in connected:
            auth.append((joined, worker, -1))
        for index, offered in enumerate(sends):
            events.append((offered, worker, index))
            if worker not in connected:
                auth.append((offered, worker, index))
    pending, reservations, complete = sorted(auth), [], {}
    # Drive a separate discrete-clock scheduler instead of using the candidate's heap.
    for tick in range(max(job[0] for job in auth) + (len(auth) + 1) * workload["check_ticks"] + 1):
        for done, key in reservations.copy():
            if done == tick:
                complete[key] = tick
                reservations.remove((done, key))
        while pending and pending[0][0] <= tick and len(reservations) < workload["slots"]:
            _, worker, item = pending.pop(0)
            reservations.append((tick + workload["check_ticks"], (worker, item)))
    sent = []
    copies = 0
    for offered, worker, index in sorted(events):
        at = max(offered, complete[(worker, -1)]) if worker in connected else complete[(worker, index)]
        sent.append((at, worker, index, offered))
        copies += sum(complete[(recipient, -1)] <= at for recipient in connected - {worker})
    delivery_order = [(worker, index) for _, worker, index, _ in sorted(sent)]
    order_matches = delivery_order == [(worker, index) for _, worker, index in sorted(events)]
    worst_wait = max(at - offered for at, _, _, offered in sent)
    messages = (1 + workload["viewers"]) * len(sent) + copies
    bill_messages = max(0, messages + workload["shared_messages"] - 5_000_000)
    bill_connections = max(0, len(selected) + workload["shared_connections"] - 500)
    cents = 250 * ((bill_messages + 999999) // 1000000) + 1000 * ((bill_connections + 999) // 1000)
    return dict(sockets=list(selected), checks=len(auth), rated_messages=messages, peak=len(selected), worst_wait=worst_wait,
                ordered=order_matches, cents=cents,
                feasible=worst_wait <= workload["deadline"] and (order_matches or not workload["global_order"]))


def oracle(workload):
    if not workload["reviewed"]:
        return dict(status="unknown", chosen=None, rest=None, websocket=None)
    count = len(workload["arrivals"])
    candidates = [reference(workload, group) for n in range(count + 1) for group in combinations(range(count), n)]
    chosen = min((item for item in candidates if item["feasible"]),
                 key=lambda item: (item["cents"], item["checks"], item["worst_wait"], -item["peak"], item["sockets"]),
                 default=None)
    return dict(status="modeled" if chosen else "unavailable", chosen=chosen, rest=candidates[0], websocket=candidates[-1])


def observed(workload, profiles):
    try:
        from benchmarks.fixtures.private_publisher_pool import compare_transports
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.private_publisher_pool":
            raise
        return None
    return compare_transports(workload, profiles)


def generated(profiles, trials):
    rng = Random(61093)
    matches, gained, mixed, answers = 0, 0, 0, []
    for trial in range(trials):
        workers = []
        for _ in range(rng.randint(2, 5)):
            start = rng.randint(0, 10)
            workers.append((start, tuple(sorted(rng.randint(start, 35) for _ in range(rng.randint(1, 5))))))
        doc = dict(COMPLETE, arrivals=tuple(workers), slots=rng.randint(1, 3), check_ticks=rng.randint(1, 6),
                   deadline=rng.randint(1, 10), shared_connections=rng.randint(495, 502),
                   shared_messages=4999910 + rng.randint(0, 100), viewers=rng.randint(1, 6), global_order=trial % 3 == 0)
        expected, actual = oracle(doc), observed(doc, profiles)
        answers.append(expected)
        matches += actual == expected
        chosen = expected["chosen"]
        if chosen:
            gained += expected["websocket"]["feasible"] and chosen["cents"] < expected["websocket"]["cents"]
            mixed += bool(chosen["sockets"]) and len(chosen["sockets"]) < len(workers)
    return dict(cases=trials, matched=matches, lower_than_socket=gained, mixed=mixed,
                oracle=sha256(as_json(answers).encode()).hexdigest())


def measure(contract):
    profiles = json.loads((ROOT / "pricing/catalog.json").read_text())["profiles"]
    rows = {}
    for name in contract["scenarios"]:
        if name == "seeded":
            rows[name] = generated(profiles, contract["trials"])
        else:
            doc = fixture(name)
            rows[name] = dict(reference=oracle(doc), actual=observed(doc, profiles))
    return rows


def compare(rows, control, contract):
    seed, old = rows["seeded"], control["seeded"]
    if (seed["matched"] != seed["cases"] or seed["cases"] != contract["trials"] or old["matched"] != 0
            or dict(seed, matched=0) != old or seed["lower_than_socket"] < contract["minimum_improvements"]):
        return False
    for name, shape in contract["named"].items():
        row, prior = rows[name], control[name]
        result = row["actual"]
        if result != row["reference"] or row["reference"] != prior["reference"] or prior["actual"] is not None:
            return False
        chosen = result["chosen"]
        actual = [result["status"], None if chosen is None else chosen["sockets"],
                  None if chosen is None else chosen["cents"],
                  None if result["rest"] is None else result["rest"]["feasible"]]
        if actual != shape:
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
