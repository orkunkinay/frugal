"""Measure headroom profile preparation shared by named scenarios."""

from hashlib import sha256
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine import phase_headroom

SUITE = "reuse-shared-headroom-profile"
PROTOCOL = "rsi/shared-headroom-profile-protocol-v1.json"
HARNESS = "benchmarks/rsi_prepare_schedule_profile.py"


def profile(segments, caps):
    return [dict(until=3*(index+1), usage={key:[index%(amount//4+1),amount//2] for key,amount in caps.items()})
            for index in range(segments)]


def job(duration,caps):
    return [dict(duration=duration,demand={key:3 for key in caps})]


def fixture(name):
    caps=dict(cpu=20, memory=32, connections=26)
    size=240 if name=="wide" else 8
    hz=size*3
    data=dict(version=1,scope="prepared-profile-test",through=hz,release=0,deadline=hz,capacity=caps,
              profile=profile(size,caps))
    if name == "legacy":
        data["phases"]=job(5,caps)
        return data
    n=16 if name=="wide" else 2 if name=="changed-between-runs" else 4
    data["scenarios"]={f"case-{index}":dict(phases=job(2+index,caps)) for index in range(n)}
    if name in {"alternating","all-overrides","unused-shared-invalid","override-failure"}:
        keys=tuple(data["scenarios"])
        for index in (range(0,n,2) if name=="alternating" else range(n) if name!="override-failure" else [2]):
            data["scenarios"][keys[index]]["profile"]=profile(size,caps)
        if name=="unused-shared-invalid":
            data["profile"]=[]
        if name=="override-failure":
            data["scenarios"][keys[2]]["profile"]=[]
    return data


def measure(contract):
    rows={}
    for name in contract["scenarios"]:
        doc=fixture(name)
        with (patch.object(phase_headroom,"profile_segments",wraps=phase_headroom.profile_segments) as segments,
              patch.object(phase_headroom,"usage_range",wraps=phase_headroom.usage_range) as ranges):
            try:
                observed=[phase_headroom.schedule_headroom(doc)]
                if name=="changed-between-runs":
                    doc["profile"][0]["usage"]["cpu"]=[20,20]
                    observed.append(phase_headroom.schedule_headroom(doc))
            except ValueError as error:
                observed=[str(error)]
        rows[name]=dict(calls=[segments.call_count,ranges.call_count],
                        changed=len(observed)==2 and observed[0]!=observed[1],
                        digest=sha256(as_json(observed).encode()).hexdigest())
    return rows


def compare(rows,baseline,contract):
    return (rows["changed-between-runs"]["changed"]
            and all(before["calls"]==shape[0] and after["calls"]==shape[1]
                    and after["digest"]==before["digest"] and after["changed"]==before["changed"]
                    for name,shape in contract["calls"].items()
                    for before,after in [(baseline[name],rows[name])]))


if __name__=="__main__":
    run(ROOT,SUITE,PROTOCOL,HARNESS,measure,compare,description=__doc__)
