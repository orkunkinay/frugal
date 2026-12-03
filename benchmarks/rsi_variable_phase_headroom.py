"""Check variable-duration phase starts against every small execution trace."""

from hashlib import sha256
from itertools import product
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_phase_headroom import HUGE, document, fixture as fixed_case, intervals, summarize
from engine.data import as_json
from engine.phase_headroom import schedule_headroom

SUITE = "variable-phase-headroom-scheduling"
PROTOCOL = "rsi/variable-phase-headroom-protocol-v1.json"
HARNESS = "benchmarks/rsi_variable_phase_headroom.py"


def fixture(name):
    if name == "fixed-exact":
        return fixed_case("particular-phase")
    cases = {
        "quiet-fit": document(8,[(3,[7,7]),(6,[2,2]),(8,[7,7])],[([1,2],3),([2,3],8)]),
        "known-uniform": document(20,[(20,[2,2])],[([1,3],5),([2,6],4)]),
        "jointly-impossible": document(6,[(2,[10,10]),(3,[0,0]),(4,[10,10]),(5,[5,5]),(6,[10,10])],
                                     [([1,3],0),(1,10),(1,5)]),
        "unknown-high": document(9,[(4,[0,None]),(9,[0,0])],[([2,3],3),([1,4],7)]),
        "finish-range": document(3,[(3,[2,2])],[([3,8],1)]),
        "huge": document(HUGE,[(HUGE-9,[5,5]),(HUGE,[0,0])],[([7,9],7)]),
        "too-short": document(3,[(3,[0,0])],[([4,9],3)]),
        "inverted": document(8,[(8,[0,0])],[([3,2],5)]),
        "zero-low": document(8,[(8,[0,0])],[([0,3],5)]),
    }
    return cases[name]


def outcomes(doc):
    tracked = {}
    end = 0
    for row in doc["profile"]:
        for name,bounds in row["usage"].items():
            tracked.setdefault(name,[]).extend([bounds] * (row["until"]-end))
        end=row["until"]
    durations = []
    for phase in doc["phases"]:
        raw=phase["duration"]
        durations.append(range(raw[0],raw[1]+1) if isinstance(raw,list) else [raw])
    possibilities=list(product(*durations))
    guaranteed, possible = [], []
    for start in range(doc["release"],doc["deadline"]):
        over_all, at_least_one = True, False
        for choice in possibilities:
            end_at = start+sum(choice)
            if end_at>doc["deadline"]:
                over_all=False
                continue
            tick=start
            may_enter = certain = True
            for phase,length in zip(doc["phases"],choice,strict=True):
                for meter, amount in phase["demand"].items():
                    cap=doc["capacity"][meter]
                    for low,high in tracked[meter][tick:tick+length]:
                        may_enter = may_enter and low+amount<=cap
                        certain = certain and high is not None and high+amount<=cap
                tick += length
            at_least_one |= may_enter
            over_all &= certain
        if over_all:
            guaranteed.append(start)
        if at_least_one:
            possible.append(start)
    result=summarize(intervals(guaranteed),intervals(possible))
    shortest,longest=min(map(sum,possibilities)),max(map(sum,possibilities))
    result["job_duration"] = shortest if shortest==longest else None
    if shortest!=longest:
        result["job_duration_bounds"] = {"low":shortest,"high":longest}
    return result


def summarize_candidate(doc):
    try:
        report=schedule_headroom(doc)
    except ValueError:
        return {"invalid":True}
    return {key:report[key] for key in ("status","guaranteed","possible","earliest","guaranteed_count",
                                        "possible_count","job_duration","job_duration_bounds") if key in report}


def generated(trials):
    rng=Random(12407)
    match=with_uncertainty=unchanged=0
    fingerprints=[]
    for _ in range(trials):
        horizon=rng.randint(5,28)
        capacity={f"meter-{i}":rng.randint(6,12) for i in range(rng.randint(1,2))}
        edges=sorted(rng.sample(range(1,horizon),rng.randrange(min(6,horizon-1))))+[horizon]
        segments=[]
        for end in edges:
            values={}
            for meter,cap in capacity.items():
                low=rng.randrange(cap)
                values[meter]=[low,None if rng.random()<.10 else rng.randint(low,cap+1)]
            segments.append((end,values))
        phases=[([low,low+rng.randint(0,3)],{meter:rng.randint(0,4) for meter in capacity})
                for low in [rng.randint(1,3) for _ in range(rng.randint(1,3))]]
        release=rng.randrange(horizon//2+1)
        doc=document(horizon,segments,phases,capacity=capacity,release=release)
        reference=outcomes(doc)
        match += summarize_candidate(doc)==reference
        with_uncertainty += reference["possible"]!=reference["guaranteed"]
        unchanged += reference["job_duration"] is not None
        fingerprints.append(reference)
    return dict(cases=trials,matched=match,with_uncertainty=with_uncertainty,exact_durations=unchanged,
                oracle=sha256(as_json(fingerprints).encode()).hexdigest())


def measure(contract):
    rows={}
    for name in contract["scenarios"]:
        if name=="seeded":
            rows[name]=generated(contract["trials"])
        else:
            doc=fixture(name)
            result=summarize_candidate(doc)
            rows[name]=dict(result=result,reference=None if name in contract["special"] else outcomes(doc))
    return rows


def compare(rows, baseline, contract):
    seen,old=rows["seeded"],baseline["seeded"]
    if (seen["matched"]!=contract["trials"] or old["matched"]!=0
            or seen["with_uncertainty"]<contract["minimum_uncertain"] or dict(seen,matched=0)!=old):
        return False
    if rows["fixed-exact"] != baseline["fixed-exact"]:
        return False
    for name,row in rows.items():
        if name=="seeded":
            continue
        if row["result"]!=contract["special"].get(name,row["reference"]) or row["reference"]!=baseline[name]["reference"]:
            return False
    return rows["jointly-impossible"]["result"]["possible"]==[] and rows["quiet-fit"]["result"]["guaranteed"]==[]


if __name__=="__main__":
    run(ROOT,SUITE,PROTOCOL,HARNESS,measure,compare,inputs=("benchmarks/rsi_phase_headroom.py",),description=__doc__)
