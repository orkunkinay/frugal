"""Compare local Durable Object request shapes and projected request blocks."""

from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.local_miniflare import LOCK, run_lab
from engine.cost import prices, quote
from engine.data import load

SUITE = "durable-object-rpc-session-shapes"
PROTOCOL = "rsi/durable-rpc-sessions-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_rpc_sessions.py"
RUNNER = "benchmarks/durable_local/rpc_run.mjs"
PROFILE = "cloudflare-durable-objects-paid"
INPUTS = (LOCK, "benchmarks/local_miniflare.py", RUNNER, "benchmarks/durable_local/rpc_fixture.mjs")


def request_charges(physical_calls, scenarios):
    book = prices(load(ROOT / "pricing/catalog.json"))
    result = []
    for already_used in scenarios:
        sample = {"objects/requests": dict(unit="count", value=already_used + physical_calls),
                  "objects/duration_gb_s": dict(unit="GB-s", value=0)}
        bill = quote(book, {"objects": PROFILE}, sample, "USD", "2026-12-03")
        result.append(format(bill["modeled_total"].normalize(), "f"))
    return result


def measure(contract):
    rows = run_lab(ROOT, RUNNER, contract["miniflare"])
    rows["projected_request_charges"] = {
        variant: request_charges(data["cases"]["full"]["work"]["direct"], contract["prior_usage"])
        for variant, data in rows.items() if data is not None
    }
    return rows


def compare(rows, reference, contract):
    if (rows["baseline"] != reference["baseline"] or reference["batch"] is not None or reference["view"] is not None
            or rows["projected_request_charges"] != contract["charges"]
            or reference["projected_request_charges"] != {"baseline": contract["charges"]["baseline"]}):
        return False
    for variant in ("baseline", "batch", "view"):
        report = rows[variant]
        for name, target in contract["cases"].items():
            before = report["cases"][name]
            work = before["work"]
            if ([work["direct"], work["nested"], work["released"]] != target[variant]
                    or {key: value for key, value in before.items() if key != "work"} != target["response"]):
                return False
        if report["repeated"] != [report["cases"]["full"]] * contract["repeat"]:
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
