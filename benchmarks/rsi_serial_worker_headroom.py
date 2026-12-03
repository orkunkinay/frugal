"""Compare a single-worker headroom planner with exhaustive small schedules."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_phase_headroom import HUGE, intervals
from engine.data import as_json

SUITE = "serial-worker-headroom-scheduling"
PROTOCOL = "rsi/serial-worker-headroom-protocol-v1.json"
HARNESS = "benchmarks/rsi_serial_worker_headroom.py"


def unit(length,starts,possible=None):
    return dict(duration=length, guaranteed=starts, possible=starts if possible is None else possible)


def workload(jobs,available=0):
    return dict(version=1,scope="fixture",available=available,jobs=jobs)


def fixture(name):
    cases={
        "reorder":workload({"later":unit(2,[[3,3]]),"early":unit(2,[[0,0]])}),
        "overlap":workload({"one":unit(2,[[0,0]]),"two":unit(2,[[0,0]])}),
        "uncertain":workload({"one":unit(2,[],[[0,0]]),"two":unit(2,[[3,3]])}),
        "worker-ready-later":workload({"one":unit(3,[[0,2],[5,7]]),"two":unit(2,[[0,15]])},available=3),
        "all-required":workload({"one":unit(2,[[0,5]]),"two":unit(2,[],[]),"three":unit(2,[[0,6]])}),
        "uncovered-proven":workload({"one":unit(2,[[3,4]],[[4,6]])}),
        "empty":workload({}),
        "zero-duration":workload({"one":unit(0,[[0,2]])}),
        "huge":workload({f"job-{index:02}":unit(2+index%3,[[HUGE-48,HUGE-4]]) for index in range(12)},available=HUGE-48),
    }
    return cases[name]


def exhaustive(ready,jobs,key):
    best=None

    def try_job(available, remaining):
        nonlocal best
        if not remaining:
            best=available if best is None else min(best,available)
            return
        if best is not None and available>=best:
            return
        for name,row in remaining.items():
            targets={job:info for job,info in remaining.items() if job!=name}
            for start,end in row[key]:
                for tick in range(max(available,start),end+1):
                    try_job(tick+row["duration"],targets)

    try_job(ready,jobs)
    return best


def reference(doc):
    first,second=(exhaustive(doc["available"],doc["jobs"],key) for key in ("guaranteed","possible"))
    return [first,second]


def valid_schedule(plan,doc,key):
    if plan is None:
        return True
    available=doc["available"]
    seen=set()
    for row in plan["jobs"]:
        name=row["id"]
        if name not in doc["jobs"] or name in seen:
            return False
        job=doc["jobs"][name]
        if (row["start"]<available or row["finish"]!=row["start"]+job["duration"]
                or not any(low<=row["start"]<=high for low,high in job[key])):
            return False
        seen.add(name)
        available=row["finish"]
    return seen==doc["jobs"].keys() and plan["finish"]==available


def evaluate(doc):
    try:
        from engine.serial_headroom import schedule_serial
    except ModuleNotFoundError as error:
        if error.name!="engine.serial_headroom":
            raise
        return None
    try:
        report=schedule_serial(doc)
    except ValueError:
        return dict(invalid=True)
    good=[valid_schedule(report[key],doc,key) for key in ("guaranteed","possible")]
    ends=[report[key]["finish"] if report[key] else None for key in ("guaranteed","possible")]
    return dict(status=report["status"],ends=ends,valid=all(good),
                orders=[[item["id"] for item in report[key]["jobs"]] if report[key] else None
                        for key in ("guaranteed","possible")])


def generated(trials):
    rng=Random(3418)
    exact=feasible=uncertain=impossible=0
    expected=[]
    for trial in range(trials):
        jobs={}
        for n in range(rng.randint(1,5)):
            valid=[time for time in range(11) if rng.random()<.38]
            proven=[time for time in valid if trial%4==0 or rng.random()<.65]
            jobs[f"job-{n}"]=unit(rng.randint(1,4),intervals(proven),intervals(valid))
        data=workload(jobs,rng.randrange(4))
        valid,possible=reference(data)
        expected.append([valid,possible])
        state="feasible" if valid is not None else "unresolved" if possible is not None else "impossible"
        result=evaluate(data)
        exact += result is not None and result["ends"]==[valid,possible] and result["status"]==state and result["valid"]
        feasible += state=="feasible"
        uncertain += state=="unresolved"
        impossible += state=="impossible"
    return dict(cases=trials,matched=exact,feasible=feasible,unresolved=uncertain,impossible=impossible,
                oracle=sha256(as_json(expected).encode()).hexdigest())


def measure(contract):
    rows={}
    for name in contract["scenarios"]:
        if name=="seeded":
            rows[name]=generated(contract["trials"])
        else:
            data=fixture(name)
            rows[name]=dict(result=evaluate(data),target=None if name in contract["special"] else reference(data))
    return rows


def compare(rows,baseline,contract):
    seed,prior=rows["seeded"],baseline["seeded"]
    if (seed["matched"]!=seed["cases"] or seed["cases"]!=contract["trials"] or prior["matched"]!=0
            or dict(seed,matched=0)!=prior or min(seed[key] for key in ("feasible","unresolved","impossible"))<2):
        return False
    for name,row in rows.items():
        if name=="seeded":
            continue
        if baseline[name]["result"] is not None or row["target"]!=baseline[name]["target"]:
            return False
        actual=row["result"]
        if name in contract["special"]:
            if any(actual.get(key)!=value for key,value in contract["special"][name].items()):
                return False
        elif actual["ends"]!=row["target"] or not actual["valid"]:
            return False
    return rows["reorder"]["result"]["orders"]==[["early","later"],["early","later"]]


if __name__=="__main__":
    run(ROOT,SUITE,PROTOCOL,HARNESS,measure,compare,inputs=("benchmarks/rsi_phase_headroom.py",),description=__doc__)
