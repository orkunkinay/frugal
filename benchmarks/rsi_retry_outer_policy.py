"""Compare outer retry decisions with the SDK's real retry rules on a virtual clock."""

from email.utils import formatdate
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "model-retry-outer-provider-signals"
PROTOCOL = "rsi/retry-outer-policy-protocol-v1.json"
HARNESS = "benchmarks/rsi_retry_outer_policy.py"
EPOCH = 1796169600
DEADLINE = 5


def actions(name):
    return {
        "sustained": ["500"] * 9,
        "recovery": ["500"] * 5 + ["ok"],
        "regular": ["500", "500", "ok"],
        "provider-stop": ["stop"] * 3,
        "long-delay": ["after-130"] * 3,
        "short-delay": ["500", "500", "after-2", "ok"],
        "dated-delay": ["500", "500", "dated-4", "ok"],
        "past-deadline": ["500", "500", "after-4", "ok"],
        "inner-deadline": ["after-10", "ok"],
        "invalid-delay": ["500", "500", "after-invalid", "ok"],
        "connection": ["connect"] * 4 + ["ok"],
    }[name]


def observe(name, outer_attempts, sdk_retries, guard):
    import httpx2
    import openai
    from openai import _base_client

    replies = actions(name)
    elapsed, received, recorded = 0.0, [], "none"

    def sleep(seconds):
        nonlocal elapsed
        elapsed += seconds

    def handle(request):
        if request.url.host != "frugal-fixture.invalid" or request.url.path != "/v1/responses":
            raise ValueError("fixture request escaped its local endpoint")
        action = replies[len(received)]
        received.append(action)
        if action == "connect":
            raise httpx2.ConnectError("synthetic connection failure", request=request)
        if action == "ok":
            return httpx2.Response(200, json={"id": "resp_fixture", "object": "response", "status": "completed",
                                              "created_at": 0, "model": "fixture", "output": []})
        headers = {}
        if action == "stop":
            headers["x-should-retry"] = "false"
        elif action.startswith("after-"):
            headers["retry-after"] = action.removeprefix("after-")
        elif action.startswith("dated-"):
            headers["retry-after"] = formatdate(EPOCH + int(action.removeprefix("dated-")), usegmt=True)
        return httpx2.Response(500, headers=headers, json={"error": {"message": "synthetic failure"}})

    with httpx2.Client(transport=httpx2.MockTransport(handle), trust_env=False) as http:
        with openai.OpenAI(base_url="http://frugal-fixture.invalid/v1", api_key="fixture-only",
                           http_client=http, max_retries=sdk_retries) as client, patch.object(
                               _base_client.time, "sleep", new=sleep), patch.object(
                               _base_client.time, "time", new=lambda: EPOCH + elapsed), patch.object(
                               _base_client, "random", return_value=0):
            for index in range(outer_attempts):
                try:
                    response = client.responses.create(model="fixture", input="synthetic")
                    recorded = response.id
                    break
                except openai.APIConnectionError:
                    recorded = "connection-failure"
                    headers = {}
                except openai.APIStatusError as error:
                    recorded = f"http-{error.status_code}"
                    headers = error.response.headers
                    if error.status_code < 500:
                        break
                if guard and index + 1 < outer_attempts:
                    wait = guard(headers, EPOCH + elapsed, DEADLINE - elapsed)
                    if wait is None:
                        break
                    sleep(wait)
    return [len(received), round(elapsed * 1000), recorded]


def measure(contract):
    try:
        versions = {name: version(name) for name in contract["versions"]}
    except PackageNotFoundError:
        raise ValueError("install the reviewed optional SDK versions for this experiment") from None
    if versions != contract["versions"]:
        raise ValueError("install the reviewed optional SDK versions for this experiment")
    try:
        from benchmarks.fixtures.outer_retry_signal import outer_delay
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.outer_retry_signal":
            raise
        outer_delay = None
    return {name: dict(stacked=observe(name, 3, 2, None), single=observe(name, 1, 8, None),
                       guarded=observe(name, 3, 2, outer_delay) if outer_delay is not None else None)
            for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (all(rows[name][label] == old[label] for name, old in baseline.items() for label in ("stacked", "single"))
            and all(old["guarded"] is None and rows[name]["guarded"] == contract["guarded"][name]
                    for name, old in baseline.items())
            and rows["recovery"]["single"][1] > 5000 >= rows["recovery"]["guarded"][1]
            and rows["provider-stop"]["guarded"][0] < rows["provider-stop"]["stacked"][0]
            and rows["long-delay"]["guarded"][0] < rows["long-delay"]["stacked"][0])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
