"""Measure a shared attempt budget before a real async SDK reaches its transport."""

import asyncio
from contextlib import nullcontext
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "async-model-transport-attempt-boundary"
PROTOCOL = "rsi/model-attempt-boundary-protocol-v1.json"
HARNESS = "benchmarks/rsi_model_attempt_boundary.py"


def fixture(name):
    pairs = {
        "ready": [(2, 0)],
        "zero": [(0, 0)],
        "late": [(6, 5)],
        "persistent": [(4, 9)],
        "over-limit": [(6, 6)],
        "independent": [(2, 2), (3, 1)],
        "shared": [(None, 1), (None, 1)],
        "missing-scope": [(None, 0)],
        "after-reset": [(1, 0), (None, 0)],
    }
    return pairs[name]


async def observed(name, factory):
    import httpx2
    import openai
    from openai import _base_client

    config = fixture(name)
    calls = [0] * len(config)
    boundary = factory() if factory is not None else None
    hook_calls = 0

    async def yield_turn(_):
        await asyncio.sleep(0)

    async def reserve(request):
        nonlocal hook_calls
        hook_calls += 1
        if boundary is not None:
            await boundary.authorize(request)

    async def handle(request):
        if request.url.host != "frugal-fixture.invalid" or request.url.path != "/v1/responses":
            raise ValueError("fixture request escaped its local endpoint")
        job = int(json.loads(request.content)["input"])
        calls[job] += 1
        await asyncio.sleep(0)
        if calls[job] <= config[job][1]:
            return httpx2.Response(500, json={"error": {"message": "synthetic failure"}})
        return httpx2.Response(200, json={"id": "resp_fixture", "object": "response", "status": "completed",
                                          "created_at": 0, "model": "fixture", "output": []})

    def enter(cap):
        return boundary.scope(cap) if boundary is not None and cap is not None else nullcontext()

    async with httpx2.AsyncClient(transport=httpx2.MockTransport(handle), trust_env=False,
                                 event_hooks={"request": [reserve]}) as http:
        async with openai.AsyncOpenAI(base_url="http://frugal-fixture.invalid/v1", api_key="fixture-only",
                                      http_client=http) as client, patch.object(_base_client.anyio, "sleep", yield_turn):
            async def call(job, cap):
                with enter(cap):
                    for _ in range(3):
                        try:
                            response = await client.responses.create(model="fixture", input=str(job))
                            return "ok" if response.id == "resp_fixture" else "wrong-response"
                        except openai.APIStatusError:
                            continue
                        except RuntimeError as error:
                            if boundary is None or not isinstance(error, boundary.denial):
                                raise
                            return "denied"
                return "failed"

            with enter(3 if name == "shared" else None):
                if name == "after-reset":
                    outcomes = [await call(job, cap) for job, (cap, _) in enumerate(config)]
                else:
                    outcomes = await asyncio.gather(*(call(job, cap) for job, (cap, _) in enumerate(config)))
    return [sum(calls), hook_calls, sorted(outcomes), sorted(calls)]


def scope_control(boundary):
    if boundary is None:
        return None
    boundary = boundary()
    with boundary.scope(2):
        try:
            with boundary.scope(9):
                return "replaced"
        except ValueError:
            return "protected"


def measure(contract):
    try:
        versions = {name: version(name) for name in contract["versions"]}
    except PackageNotFoundError:
        raise ValueError("install the reviewed optional SDK versions for this experiment") from None
    if versions != contract["versions"]:
        raise ValueError("install the reviewed optional SDK versions for this experiment")
    try:
        from benchmarks.fixtures.model_attempt_cap import AttemptBoundary
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.model_attempt_cap":
            raise
        AttemptBoundary = None
    rows = {name: dict(ordinary=asyncio.run(observed(name, None)),
                       guarded=asyncio.run(observed(name, AttemptBoundary)) if AttemptBoundary else None)
            for name in contract["scenarios"] if name != "scope"}
    rows["scope"] = scope_control(AttemptBoundary)
    return rows


def compare(rows, baseline, contract):
    return (baseline["scope"] is None and rows["scope"] == "protected"
            and all(old["guarded"] is None and rows[name]["ordinary"] == old["ordinary"]
                    and rows[name]["guarded"] == contract["expected"][name]
                    for name, old in baseline.items() if name != "scope"))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
