"""Replay an async operation deadline during an SDK retry or a started request."""

import asyncio
from contextlib import asynccontextmanager
from importlib.metadata import PackageNotFoundError, version
import json
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.model_attempt_cap import AttemptBoundary
from benchmarks.frozen_checked import run

SUITE = "async-model-operation-deadline"
PROTOCOL = "rsi/model-deadline-protocol-v1.json"
HARNESS = "benchmarks/rsi_model_operation_deadline.py"
INPUTS = ("benchmarks/fixtures/model_attempt_cap.py",)
SLEEP = {"retry-sleep", "fresh-operation", "detached"}


@asynccontextmanager
async def count_only(boundary, allowance, _):
    with boundary.scope(allowance):
        yield None


async def observe(name, scope):
    import httpx2
    import openai
    from openai import _base_client

    boundary = AttemptBoundary()
    paused, release = asyncio.Event(), asyncio.Event()
    ready = asyncio.get_running_loop().create_future()
    physical = {}
    children = []

    async def sdk_wait(_):
        if name in SLEEP:
            paused.set()
            await release.wait()
        else:
            await asyncio.sleep(0)

    async def send(request):
        if request.url.host != "frugal-fixture.invalid" or request.url.path != "/v1/responses":
            raise ValueError("fixture request escaped its local endpoint")
        job = json.loads(request.content)["input"]
        physical[job] = physical.get(job, 0) + 1
        if job == "primary" and physical[job] == 1:
            if name in SLEEP:
                return httpx2.Response(500, json={"error": {"message": "synthetic failure"}})
            if name != "fast":
                paused.set()
                try:
                    await release.wait()
                except asyncio.CancelledError:
                    if name != "swallowed-cancel":
                        raise
                    return httpx2.Response(500, json={"error": {"message": "synthetic failure"}})
        return httpx2.Response(200, json={"id": "resp_fixture", "object": "response", "status": "completed",
                                          "created_at": 0, "model": "fixture", "output": []})

    with patch.object(_base_client.anyio, "sleep", sdk_wait):
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(send), trust_env=False,
                                     event_hooks={"request": [boundary.authorize]}) as transport, openai.AsyncOpenAI(
                base_url="http://frugal-fixture.invalid/v1", api_key="fixture-only", http_client=transport) as client:
            async def call(job):
                try:
                    result = await client.responses.create(model="fixture", input=job)
                    return "ok" if result.id == "resp_fixture" else "wrong-result"
                except boundary.denial:
                    return "denied"

            async def detached():
                await release.wait()
                return await call("child")

            async def owner():
                try:
                    async with scope(boundary, 3, None) as timer:
                        ready.set_result(timer)
                        if name == "detached":
                            children.append(asyncio.create_task(detached()))
                        return await call("primary")
                except TimeoutError:
                    return "timeout"
                except asyncio.CancelledError:
                    return "cancelled"

            task = asyncio.create_task(owner())
            timer = await ready
            if name != "fast":
                await paused.wait()
                if name == "external-cancel":
                    task.cancel()
                elif timer is not None:
                    timer.reschedule(asyncio.get_running_loop().time())
                else:
                    release.set()
            outcomes = {"primary": await task}
            if children:
                release.set()
                outcomes["child"] = await children[0]
            if name == "fresh-operation":
                with boundary.scope(1):
                    outcomes["fresh"] = await call("fresh")
    return dict(outcomes=outcomes, physical=physical)


def measure(contract):
    try:
        versions = {name: version(name) for name in contract["versions"]}
    except PackageNotFoundError:
        raise ValueError("install the reviewed optional SDK versions for this experiment") from None
    if versions != contract["versions"]:
        raise ValueError("install the reviewed optional SDK versions for this experiment")
    try:
        from benchmarks.fixtures.model_operation_deadline import attempt_scope
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.model_operation_deadline":
            raise
        attempt_scope = None
    rows = {}
    for name in contract["scenarios"]:
        baseline = asyncio.run(asyncio.wait_for(observe(name, count_only), timeout=10))
        refined = (asyncio.run(asyncio.wait_for(observe(name, attempt_scope), timeout=10))
                   if attempt_scope is not None else None)
        rows[name] = dict(count_only=baseline, with_deadline=refined)
    return rows


def compare(rows, baseline, contract):
    return (all(row["count_only"] == baseline[name]["count_only"] and baseline[name]["with_deadline"] is None
                and row["with_deadline"] == contract["expected"][name] for name, row in rows.items())
            and rows["retry-sleep"]["with_deadline"]["physical"]["primary"] <
            rows["retry-sleep"]["count_only"]["physical"]["primary"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
