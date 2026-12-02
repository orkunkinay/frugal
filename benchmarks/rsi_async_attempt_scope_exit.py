"""Check that ending an async attempt scope revokes inherited future reservations."""

import asyncio
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.model_attempt_cap import AttemptBoundary
from benchmarks.frozen_checked import run

SUITE = "close-inherited-model-attempt-scope"
PROTOCOL = "rsi/attempt-scope-exit-protocol-v1.json"
HARNESS = "benchmarks/rsi_async_attempt_scope_exit.py"


async def observe(name):
    import httpx2
    import openai
    from openai import _base_client

    boundary = AttemptBoundary()
    started, release = asyncio.Event(), asyncio.Event()
    physical = {}
    hooks = 0

    async def no_wait(_):
        await asyncio.sleep(0)

    async def attempt(request):
        nonlocal hooks
        hooks += 1
        await boundary.authorize(request)

    async def respond(request):
        if request.url.host != "frugal-fixture.invalid" or request.url.path != "/v1/responses":
            raise ValueError("fixture request escaped its local endpoint")
        job = json.loads(request.content)["input"]
        physical[job] = physical.get(job, 0) + 1
        if name == "in-flight" and physical[job] == 1:
            started.set()
            await release.wait()
            return httpx2.Response(500, json={"error": {"message": "synthetic failure"}})
        return httpx2.Response(200, json={"id": "resp_fixture", "object": "response", "status": "completed",
                                          "created_at": 0, "model": "fixture", "output": []})

    with patch.object(_base_client.anyio, "sleep", new=no_wait):
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(respond), trust_env=False,
                                     event_hooks={"request": [attempt]}) as transport, openai.AsyncOpenAI(
                base_url="http://frugal-fixture.invalid/v1", api_key="fixture-only", http_client=transport) as client:
            async def call(job):
                try:
                    result = await client.responses.create(model="fixture", input=job)
                    return "ok" if result.id == "resp_fixture" else "wrong-response"
                except boundary.denial:
                    return "denied"

            async def later(job):
                await release.wait()
                return await call(job)

            outcomes = {}
            if name == "normal":
                with boundary.scope(2):
                    outcomes["normal"] = await call("normal")
            elif name == "owner-cancel":
                children = []

                async def owner():
                    with boundary.scope(2):
                        children.append(asyncio.create_task(later("inherited")))
                        started.set()
                        await release.wait()

                task = asyncio.create_task(owner())
                await started.wait()
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    outcomes["owner"] = "cancelled"
                release.set()
                outcomes["inherited"] = await children[0]
            else:
                with boundary.scope(2):
                    if name == "in-flight":
                        child = asyncio.create_task(call("inherited"))
                        await started.wait()
                    else:
                        child = asyncio.create_task(later("inherited"))
                if name == "fresh-operation":
                    with boundary.scope(2):
                        outcomes["fresh"] = await call("fresh")
                release.set()
                outcomes["inherited"] = await child
    return dict(outcomes=outcomes, physical=physical, hook_entries=hooks)


def measure(contract):
    try:
        versions = {name: version(name) for name in contract["versions"]}
    except PackageNotFoundError:
        raise ValueError("install the reviewed optional SDK versions for this experiment") from None
    if versions != contract["versions"]:
        raise ValueError("install the reviewed optional SDK versions for this experiment")
    return {name: asyncio.run(asyncio.wait_for(observe(name), timeout=10)) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return rows == contract["expected"] and baseline == contract["baseline"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
