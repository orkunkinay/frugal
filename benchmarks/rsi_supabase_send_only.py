"""Measure send-only publisher fanout with the locked local Realtime SDK."""

from functools import partial
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import quote

SUITE = "supabase-realtime-send-only-transport"
PROTOCOL = "rsi/supabase-send-only-protocol-v1.json"
HARNESS = "benchmarks/rsi_supabase_send_only.py"
RUNNER = "benchmarks/supabase_realtime_local/publishers.mjs"
LOCK = "benchmarks/supabase_realtime_local/package-lock.json"
INPUTS = (RUNNER, LOCK, "benchmarks/supabase_realtime_local/package.json")
SCOPE = "supabase-realtime-pro-overages"


def measure(contract, mode):
    location = os.environ.get("FRUGAL_SUPABASE_NODE_ROOT")
    if not location:
        raise ValueError("FRUGAL_SUPABASE_NODE_ROOT must point to the installed Supabase test dependency")
    installed = Path(location).resolve()
    if (installed / "package-lock.json").read_bytes() != (ROOT / LOCK).read_bytes():
        raise ValueError("install the locked Supabase Realtime benchmark")
    package = json.loads((installed / "node_modules/@supabase/realtime-js/package.json").read_text())
    if package["version"] != contract["library_version"]:
        raise ValueError("Realtime SDK version differs from the frozen protocol")
    env = dict(PATH=os.environ["PATH"], NODE_ENV="production", NODE_NO_WARNINGS="1",
               FRUGAL_SUPABASE_NODE_ROOT=str(installed))
    output = subprocess.check_output(["node", str(ROOT / RUNNER), mode], env=env, timeout=30)
    rows = json.loads(output)
    prices = json.loads((ROOT / "pricing/catalog.json").read_text())["profiles"]
    for row in rows.values():
        observed_messages = sum(row[key] for key in ("sends", "user_deliveries", "publisher_deliveries"))
        row["messages"] = observed_messages
        row["quotes"] = {}
        for label, assumed in contract["price_contexts"].items():
            counts = dict(realtime_messages=assumed["messages"] + observed_messages,
                          realtime_peak_connections=assumed["connections"] + row["peak"])
            usage = {f"team/{name}": dict(unit="count", value=amount) for name, amount in counts.items()}
            modeled = quote(prices, {"team": SCOPE}, usage, "USD", contract["as_of"])
            row["quotes"][label] = format(modeled["modeled_total"].normalize(), "f")
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["controls"].items():
        before, after = baseline[name], rows[name]
        fields = ("peak", "publisher_opens", "sends", "user_deliveries", "publisher_deliveries", "rest")
        if any([row[key] for key in fields] != expected[mode] for mode, row in enumerate((before, after))):
            return False
        if any(row["retained"] or row["active_after_cleanup"] for row in (before, after)):
            return False
        if expected[2] != all(before[key] == after[key] for key in ("consumers", "inbound", "receipts")):
            return False
    private, prior = rows["send-only-private"], baseline["send-only-private"]
    return (prior["quotes"] == {"near-boundary": "12.5", "spare-allowance": "0"}
            and private["quotes"] == {"near-boundary": "0", "spare-allowance": "0"}
            and rows["required-subscriber"]["inbound"] == [2, 3]
            and rows["visibility-isolation"]["consumers"] == [[1, 2, 3], []]
            and rows["forbidden"]["receipts"] == [False, False, False]
            and rows["http-throttled"]["receipts"] == [False, False, False])


if __name__ == "__main__":
    mode = "ws" if "--baseline-only" in sys.argv else "rest"
    run(ROOT, SUITE, PROTOCOL, HARNESS, partial(measure, mode=mode), compare, inputs=INPUTS, description=__doc__)
