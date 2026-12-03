"""Compare reviewed Durable Object request totals with the pricing examples."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.cost import prices, quote
from engine.data import as_json, decode_json, load

SUITE = "durable-object-rated-requests"
PROTOCOL = "rsi/durable-requests-protocol-v1.json"
HARNESS = "benchmarks/rsi_durable_requests.py"
PROFILE = "cloudflare-durable-objects-paid"
ZERO = dict(http_requests=0, websocket_upgrades=0, rpc_sessions=0, alarm_invocations=0,
            websocket_inbound_eligible=0, websocket_inbound_unclassified=0)


def model(**operations):
    return dict(version=1, scope="fixture", counts=dict(ZERO, **operations))


def measure(contract):
    if not (ROOT / "engine/durable_requests.py").is_file():
        return dict.fromkeys(contract["scenarios"])
    from engine.durable_requests import rate_requests

    fixtures = {
        "http-example": model(http_requests=1500000),
        "socket-example": model(websocket_upgrades=150000, websocket_inbound_eligible=72000000),
        "scaled-example": model(websocket_upgrades=100, websocket_inbound_eligible=259200000),
        "hibernating-example": model(websocket_upgrades=10000, websocket_inbound_eligible=432000000),
        "distinct-events": model(http_requests=8, websocket_upgrades=3, rpc_sessions=2, alarm_invocations=4,
                                 websocket_inbound_eligible=23),
        "uncertain-pricing-block": model(http_requests=1000000, websocket_inbound_unclassified=1),
        "eligible-fractional": model(http_requests=1000000, websocket_inbound_eligible=1),
        "unavailable": model(rpc_sessions=None, websocket_inbound_eligible=12, websocket_inbound_unclassified=None),
        "zero": model(),
        "maximum": model(http_requests=10**30),
        "beyond-limit": model(http_requests=10**30, websocket_inbound_eligible=1),
        "negative": model(websocket_upgrades=-1),
        "boolean": model(alarm_invocations=True),
        "fractional-count": model(http_requests="1.5"),
        "invalid-field": model(protocol_pings=300),
        "missing-field": dict(model(), counts={key: 0 for key in ZERO if key != "websocket_upgrades"}),
    }
    book = prices(load(ROOT / "pricing/catalog.json"))
    rows = {}
    for name, fixture in fixtures.items():
        try:
            report = rate_requests(fixture)
        except ValueError:
            rows[name] = "invalid"
            continue
        rates = report["rated_requests_bounds"]
        costs = []
        for value in rates.values():
            if value is None:
                costs.append(None)
            else:
                usage = {"object/requests": dict(unit="count", value=value),
                         "object/duration_gb_s": dict(unit="GB-s", value=0)}
                result = quote(book, {"object": PROFILE}, usage, "USD", "2026-12-03")
                costs.append(format(result["modeled_total"].normalize(), "f"))
        rows[name] = dict(rated=report["rated_requests"], bounds=rates, unknown=report["unavailable_counts"],
                          costs=costs, kind=report["kind"])
    with TemporaryDirectory() as directory:
        snapshot = Path(directory) / "counts.json"
        snapshot.write_text(as_json(fixtures["uncertain-pricing-block"]), encoding="utf-8")
        process = subprocess.run([sys.executable, str(ROOT / "scripts/frugal.py"), "rate-durable-requests", str(snapshot)],
                                 capture_output=True, timeout=10)
        rows["cli"] = (process.returncode == 0
                       and decode_json(process.stdout) == decode_json(as_json(rate_requests(fixtures["uncertain-pricing-block"]))))
    return decode_json(as_json(rows))


def compare(rows, reference, contract):
    return rows == contract["expected"] and all(row is None for row in reference.values())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
