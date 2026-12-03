"""Validate bounded job start intervals against a direct per-tick replay."""

from hashlib import sha256
import json
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "phase-aware-headroom-scheduling"
PROTOCOL = "rsi/phase-headroom-protocol-v1.json"
HARNESS = "benchmarks/rsi_phase_headroom.py"
HUGE = 10**12


def document(horizon, segments, phases, *, capacity=None, release=0, deadline=None):
    return dict(version=1, scope="fixture", through=horizon, release=release,
                deadline=horizon if deadline is None else deadline,
                capacity={"connections":10} if capacity is None else capacity,
                profile=[dict(until=end, usage={"connections":bounds} if isinstance(bounds, list) else bounds)
                         for end, bounds in segments],
                phases=[dict(duration=length, demand={"connections":demand} if type(demand) is int else demand)
                        for length, demand in phases])


def fixture(name):
    cases = {
        "particular-phase": document(8, [(3,[7,7]), (6,[2,2]), (8,[7,7])], [(2,3),(3,8)]),
        "spill": document(8, [(3,[0,0]), (8,[8,8])], [(4,4)]),
        "uncertain": document(8, [(4,[0,None]), (8,[8,8])], [(2,4)]),
        "not-even-possible": document(6, [(3,[7,None]), (6,[8,9])], [(2,4)]),
        "unknown-then-proven": document(8, [(4,[0,None]), (8,[2,2])], [(2,4)]),
        "zero-increase": document(8, [(4,[11,None]), (8,[2,8])], [(2,0)]),
        "exact-deadline": document(8, [(8,[2,2])], [(4,3)], release=4),
        "too-short": document(8, [(8,[2,2])], [(4,3)], release=5),
        "huge": document(HUGE, [(HUGE-9,[5,5]), (HUGE,[0,0])], [(7,7)]),
        "unknown-tail": document(8, [(4,[0,0])], [(2,4)]),
        "duplicate-boundary": document(8, [(4,[0,0]), (4,[0,0]), (8,[0,0])], [(2,4)]),
        "inverted": document(8, [(8,[6,3])], [(2,2)]),
        "no-phase": document(8, [(8,[2,2])], []),
        "two-meters": document(8, [(4,{"cpu":[7,7],"ram":[1,1]}),(8,{"cpu":[2,2],"ram":[7,7]})],
                               [(2,{"cpu":3,"ram":3}),(2,{"cpu":6,"ram":2})], capacity={"cpu":10,"ram":10}),
    }
    return cases[name]


def intervals(points):
    ranges = []
    for point in points:
        if not ranges or point > ranges[-1][1] + 1:
            ranges.append([point,point])
        else:
            ranges[-1][1] = point
    return ranges


def summarize(guaranteed, possible):
    return dict(status="feasible" if guaranteed else "unresolved" if possible else "impossible",
                guaranteed=guaranteed, possible=possible, earliest=guaranteed[0][0] if guaranteed else None,
                guaranteed_count=sum(high-low+1 for low,high in guaranteed),
                possible_count=sum(high-low+1 for low,high in possible))


def brute_force(doc):
    profile = []
    start = 0
    for segment in doc["profile"]:
        profile.extend([segment["usage"]] * (segment["until"] - start))
        start = segment["until"]
    task = [phase["demand"] for phase in doc["phases"] for _ in range(phase["duration"])]
    proven, possible = [], []
    for start in range(doc["release"],doc["deadline"]-len(task)+1):
        checks = [(profile[time][meter], phase[meter], cap)
                  for time, phase in enumerate(task,start)
                  for meter, cap in doc["capacity"].items()]
        if all(high is not None and high+need <= cap for ((_, high), need, cap) in checks):
            proven.append(start)
        if all(low+need <= cap for ((low, _), need, cap) in checks):
            possible.append(start)
    return summarize(intervals(proven), intervals(possible))


def evaluate(doc):
    try:
        from engine.phase_headroom import schedule_headroom
    except ModuleNotFoundError as error:
        if error.name != "engine.phase_headroom":
            raise
        return None
    try:
        report=schedule_headroom(doc)
    except ValueError:
        return dict(invalid=True)
    return {key:report[key] for key in ("status","guaranteed","possible","earliest","guaranteed_count","possible_count")}


def generated(trials):
    rng=Random(19231)
    expected=[]
    matched = unresolved = impossible = feasible = 0
    for _ in range(trials):
        horizon=rng.randint(4,45)
        meters={f"meter-{n}":rng.randint(4,12) for n in range(rng.randint(1,3))}
        slices=sorted(rng.sample(range(1,horizon),rng.randrange(min(7,horizon-1))))+[horizon]
        segments=[]
        for end in slices:
            usage={}
            for meter, cap in meters.items():
                low=rng.randrange(cap+2)
                usage[meter]=[low,None if rng.random()<.17 else rng.randint(low,cap+3)]
            segments.append((end,usage))
        phases=[(rng.randint(1,5),{meter:rng.randint(0,6) for meter in meters}) for _ in range(rng.randint(1,4))]
        release=rng.randrange(horizon)
        doc=document(horizon,segments,phases,capacity=meters,release=release,deadline=rng.randint(release+1,horizon))
        reference=brute_force(doc)
        matched += evaluate(doc)==reference
        unresolved += reference["status"]=="unresolved"
        impossible += reference["status"]=="impossible"
        feasible += reference["status"]=="feasible"
        expected.append(reference)
    return dict(cases=trials,matched=matched,unresolved=unresolved,impossible=impossible,feasible=feasible,
                oracle=sha256(as_json(expected).encode()).hexdigest())


def measure(contract):
    rows={}
    for name in contract["scenarios"]:
        if name=="seeded":
            rows[name]=generated(contract["trials"])
            continue
        doc=fixture(name)
        result=evaluate(doc)
        reference=None if name in contract["special"] else brute_force(doc)
        rows[name]=dict(result=result,reference=reference)
    return rows


def compare(rows, baseline, contract):
    seed,prior=rows["seeded"],baseline["seeded"]
    if (seed["cases"]!=seed["matched"] or seed["cases"]!=contract["trials"] or prior["matched"]!=0
            or dict(seed,matched=0)!=prior or min(seed["feasible"],seed["unresolved"],seed["impossible"])<2):
        return False
    for name in contract["scenarios"]:
        if name=="seeded":
            continue
        row,old=rows[name],baseline[name]
        if old["result"] is not None or row["reference"]!=old["reference"]:
            return False
        if row["result"]!=contract["special"].get(name,row["reference"]):
            return False
    return rows["particular-phase"]["result"]["guaranteed"]==[[1,1]] and rows["spill"]["result"]["status"]=="impossible"


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
