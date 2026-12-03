"""Check one shared start over coupled job and background scenarios."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_phase_headroom import HUGE, document, intervals, summarize
from benchmarks.rsi_variable_phase_headroom import outcomes
from engine.data import as_json
from engine.phase_headroom import schedule_headroom

SUITE = "joint-phase-headroom-scenarios"
PROTOCOL = "rsi/joint-phase-headroom-protocol-v1.json"
HARNESS = "benchmarks/rsi_joint_phase_scenarios.py"


def coupled(base, cases):
    base = dict(base)
    base.pop("phases")
    base["scenarios"] = {f"scenario-{index}": patch for index, patch in enumerate(cases)}
    return base


def work(*durations):
    return [dict(duration=value, demand={"connections":3}) for value in durations]


def profile(*windows):
    return [dict(until=stop, usage={"connections":bounds}) for stop,bounds in windows]


def fixture(name):
    normal=document(7,[(7,[0,0])],[(2,3),(5,3)])
    if name=="legacy":
        return normal
    if name=="correlated-duration":
        return coupled(normal,[dict(phases=work(2,5)),dict(phases=work(5,2))])
    if name=="mixed-duration":
        return coupled(normal,[dict(phases=work([1,2],[2,5])),dict(phases=work(5,2))])
    if name=="disjoint":
        return coupled(normal,[dict(phases=work(2),profile=profile((2,[0,0]),(7,[9,9]))),
                               dict(phases=work(2),profile=profile((4,[9,9]),(6,[0,0]),(7,[9,9])))])
    if name=="unknown-upper":
        return coupled(normal,[dict(phases=work(2),profile=profile((7,[0,0]))),
                               dict(phases=work(2),profile=profile((7,[0,None])))])
    if name=="huge":
        base=document(HUGE,[(HUGE-9,[5,5]),(HUGE,[0,0])],[(7,7)])
        return coupled(base,[dict(phases=[dict(duration=length,demand={"connections":7})]) for length in (7,9)])
    if name=="conflicting-phases":
        value=coupled(normal,[dict(phases=work(7))])
        value["phases"]=work(2)
        return value
    if name=="inconsistent-deadline":
        return coupled(normal,[dict(phases=work(2),deadline=8)])
    return coupled(normal,[])


def expanded(ranges):
    return {tick for low,high in ranges for tick in range(low,high+1)}


def mask(report):
    keys=("status","guaranteed","possible","earliest","guaranteed_count","possible_count",
          "job_duration","job_duration_bounds","scenarios")
    return {key:report[key] for key in keys if key in report}


def independent(data):
    if "scenarios" not in data:
        return outcomes(data)
    common={key:value for key,value in data.items() if key!="scenarios"}
    traces={name:outcomes(dict(common,**override)) for name,override in data["scenarios"].items()}
    possible=set().union(*(expanded(trace["possible"]) for trace in traces.values()))
    guaranteed=set.intersection(*(expanded(trace["guaranteed"]) for trace in traces.values()))
    durations=[trace.get("job_duration_bounds",dict(low=trace["job_duration"],high=trace["job_duration"]))
               for trace in traces.values()]
    l,h=min(item["low"] for item in durations),max(item["high"] for item in durations)
    result=summarize(intervals(sorted(guaranteed)),intervals(sorted(possible)))
    result.update(job_duration=l if l==h else None,
                  scenarios={label:{key:trace[key] for key in ("status","earliest","possible_count")}
                             for label,trace in traces.items()})
    if l!=h:result["job_duration_bounds"]=dict(low=l,high=h)
    return result


def evaluate(data):
    try:
        return mask(schedule_headroom(data))
    except (ValueError, KeyError):
        return dict(invalid=True)


def generated(trials):
    rng=Random(87923)
    matched, separated = 0,0
    answers=[]
    for _ in range(trials):
        horizon=rng.randint(7,24)
        base=document(horizon,[(horizon,[0,0])],[(1,3)],release=rng.randrange(3))
        cases=[]
        for _ in range(rng.randint(2,5)):
            edges=sorted(rng.sample(range(1,horizon),rng.randint(0,4)))+[horizon]
            segments=[]
            for stop in edges:
                low=rng.randint(0,9)
                high=None if rng.random()<.2 else rng.randint(low,12)
                segments.append((stop,[low,high]))
            durations=[]
            for _ in range(rng.randint(1,3)):
                low=rng.randint(1,3)
                durations.append(low if rng.random()<.5 else [low,low+rng.randint(1,3)])
            cases.append(dict(phases=work(*durations),profile=profile(*segments)))
        doc=coupled(base,cases)
        reference=independent(doc)
        matched += evaluate(doc)==reference
        separated += reference["guaranteed"]!=reference["possible"]
        answers.append(reference)
    return dict(cases=trials,matched=matched,separated=separated,oracle=sha256(as_json(answers).encode()).hexdigest())


def measure(contract):
    rows={}
    for name in contract["scenarios"]:
        if name=="seeded":
            rows[name]=generated(contract["trials"])
        else:
            value=fixture(name)
            rows[name]=dict(actual=evaluate(value),reference=None if name in contract["special"] else independent(value))
    return rows


def compare(rows, old, contract):
    seed, baseline=rows["seeded"],old["seeded"]
    if (seed["matched"]!=seed["cases"] or seed["cases"]!=contract["trials"] or baseline["matched"]!=0
            or dict(seed,matched=0)!=baseline or seed["separated"]<contract["minimum_separated"]
            or rows["legacy"]!=old["legacy"]):
        return False
    for name,row in rows.items():
        if name=="seeded":
            continue
        if row["reference"]!=old[name]["reference"] or row["actual"]!=contract["special"].get(name,row["reference"]):
            return False
    return rows["correlated-duration"]["actual"]["guaranteed"]==[[0,0]] and rows["disjoint"]["actual"]["guaranteed"]==[]


if __name__=="__main__":
    run(ROOT,SUITE,PROTOCOL,HARNESS,measure,compare,
        inputs=("benchmarks/rsi_phase_headroom.py","benchmarks/rsi_variable_phase_headroom.py"),description=__doc__)
