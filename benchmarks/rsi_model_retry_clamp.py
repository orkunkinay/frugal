"""Replay retry multiplication with a real local SDK and an in-process transport."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import sys
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "nested-model-retry-clamp"
PROTOCOL = "rsi/model-retry-clamp-protocol-v1.json"
HARNESS = "benchmarks/rsi_model_retry_clamp.py"


def script(name):
    return {
        "sustained": ["500"] * 9,
        "recovery": ["500"] * 5 + ["ok"],
        "early": ["500", "500", "ok"],
        "ready": ["ok"],
        "bad-request": ["400"],
        "provider-no-retry": ["do-not-retry"] * 3,
        "retry-after": ["late-retry"] * 3,
        "ambiguous": ["read-timeout"] * 4 + ["ok"],
        "connection": ["connect"] * 2 + ["ok"],
    }[name]


def request_sequence(actions, retries):
    import httpx2
    import openai
    from openai import _base_client

    physical = []
    simulated_ambiguous = 0
    outcome, tokens = None, None
    options = {} if retries is None else {"max_retries": retries}

    def handle(request):
        nonlocal simulated_ambiguous
        if request.url.host != "frugal-fixture.invalid" or request.url.path != "/v1/responses":
            raise ValueError("fixture request escaped its local endpoint")
        decision = actions[len(physical)]
        physical.append(decision)
        headers = {}
        if decision == "read-timeout":
            simulated_ambiguous += 1
            raise httpx2.ReadTimeout("synthetic response timeout", request=request)
        if decision == "connect":
            raise httpx2.ConnectError("synthetic connection failure", request=request)
        if decision == "ok":
            body = dict(id="resp_fixture", object="response", status="completed", model="fixture",
                        created_at=0, output=[], usage={"input_tokens": 10, "output_tokens": 5, "total_tokens": 15})
            return httpx2.Response(200, json=body)
        if decision == "do-not-retry":
            headers["x-should-retry"] = "false"
        elif decision == "late-retry":
            headers["retry-after"] = "130"
        status = 400 if decision == "400" else 500
        return httpx2.Response(status, headers=headers, json={"error": {"message": "synthetic failure"}})

    with httpx2.Client(transport=httpx2.MockTransport(handle), trust_env=False) as http:
        with openai.OpenAI(base_url="http://frugal-fixture.invalid/v1", api_key="fixture-only",
                           http_client=http, **options) as client, patch.object(_base_client.time, "sleep") as delay:
            for _ in range(3):
                try:
                    response = client.responses.create(model="fixture", input="synthetic input")
                    outcome, tokens = response.id, response.usage.total_tokens
                    break
                except openai.APIConnectionError:
                    outcome = "connection-failure"
                except openai.APIStatusError as error:
                    outcome = f"http-{error.status_code}"
                    if error.status_code < 500:
                        break
        waits = delay.call_count
    return [len(physical), waits, outcome, tokens, simulated_ambiguous]


def measure(contract):
    try:
        from benchmarks.fixtures.model_retry_clamp import SDK_RETRIES
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.model_retry_clamp":
            raise
        SDK_RETRIES = None
    try:
        versions = {name: version(name) for name in contract["versions"]}
    except PackageNotFoundError:
        raise ValueError("install the reviewed optional SDK versions for this experiment") from None
    if versions != contract["versions"]:
        raise ValueError("install the reviewed optional SDK versions for this experiment")
    rows = {name: dict(nested=request_sequence(script(name), None),
                       reduced=request_sequence(script(name), SDK_RETRIES) if SDK_RETRIES is not None else None)
            for name in contract["scenarios"] if name != "sdk-versions"}
    rows["sdk-versions"] = versions
    return rows


def compare(rows, baseline, contract):
    if rows["sdk-versions"] != baseline["sdk-versions"] or rows["sdk-versions"] != contract["versions"]:
        raise ValueError("unexpected SDK evidence")
    for name, expected in contract["replays"].items():
        row, old = rows[name], baseline[name]
        if [row["nested"], row["reduced"]] != expected or row["nested"] != old["nested"] or old["reduced"] is not None:
            raise ValueError("unexpected retry control evidence")
    return all(row["nested"][2:4] == row["reduced"][2:4] for name, row in rows.items()
               if name != "sdk-versions") and rows["sustained"]["reduced"][0] < rows["sustained"]["nested"][0]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
