"""Check that omitted replay responses cannot create apparent origin savings."""

from hashlib import sha256
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from benchmarks.run import AS_OF, ambleout, replay_snapshot
from engine.cost import prices
from engine.data import as_json, decode_json, load
from engine.policy import check

SUITE = "ambleout-classified-replay-coverage"
PROTOCOL = "rsi/ambleout-response-coverage-protocol-v1.json"
HARNESS = "benchmarks/rsi_ambleout_response_coverage.py"
ARCHIVE = "benchmarks/fixtures/ambleout/replay.json"
INPUTS = (ARCHIVE,)
HUMAN = "human visitors (40 sessions)"
NO_BOTS = "crawler that obeys robots.txt"


def project(before, after):
    change = dict(version=1, scope=after["scope"], match={"requests": "count"}, constraints=[
        dict(id="origin-growth", metric="origin", unit="bytes", op="max_increase", limit=0)])
    available = before["usage"].get("responses_skipped")
    if available is not None:
        change["match"]["responses_skipped"] = "count"
    return check(change, after, before, as_of=AS_OF)["checks"][0]["status"]


def economic_case(name, before_raw, after_raw):
    policy = load(ROOT / "benchmarks/fixtures/ambleout/frugal.json")
    try:
        before = replay_snapshot(name, before_raw)
        after = replay_snapshot(name, after_raw)
    except ValueError as error:
        return dict(error=str(error))
    pass_ = check(policy, after, as_of=AS_OF)["pass_"]
    origin = project(before, after)
    flags = [side["usage"].get("responses_skipped", {}).get("value") for side in (before, after)]
    return dict(error=None, skipped=flags, origin=origin, absolute=pass_)


def ordinary_report():
    return ambleout(prices(load(ROOT / "pricing/catalog.json")))["replay"]


def measure(contract):
    source = load(ROOT / ARCHIVE)["variants"]
    report = ordinary_report()
    rows = {}
    for name in contract["archived"]:
        before, after = (source[key][name] for key in ("baseline", "current"))
        row = economic_case(name, before, after)
        row["pipeline"] = report[name].get("response_accounting")
        row["legacy"] = sha256(as_json([report[name]["before"], report[name]["after"],
                                     report[name]["before_policy"], report[name]["after_policy"],
                                     report[name]["origin_regression"]]).encode()).hexdigest()
        rows[name] = row
    before, after = (source[key][HUMAN] for key in ("baseline", "current"))
    simulations = {
        "hidden-errors": (before, dict(after, cdnHits=500, invocations=0, fotBytes=0)),
        "equal-hidden-errors": (dict(before, cdnHits=before["cdnHits"] - 1), dict(after, cdnHits=after["cdnHits"] - 1)),
        "impossible-total": (before, dict(after, cdnHits=after["requests"])),
        "fractional-count": (before, dict(after, invocations="0.5")),
        "empty-demand": (dict(requests=0, invocations=0, cdnHits=0, fotBytes=0), after),
    }
    for name, (control, modified) in simulations.items():
        try:
            rows[name] = economic_case(name, control, modified)
        except ArithmeticError:
            rows[name] = dict(error="legacy-division")
    return decode_json(as_json(rows).encode())


def compare(rows, baseline, contract):
    for name in contract["archived"]:
        row, old = rows[name], baseline[name]
        if not (row["legacy"] == old["legacy"] and row["origin"] == old["origin"]
                and row["absolute"] is old["absolute"] is True and row["skipped"] == ["0", "0"]
                and row["pipeline"] == {"baseline_skipped": "0", "candidate_skipped": "0"}):
            return False
    return all(rows[name] == expected and baseline[name] == contract["baseline"][name]
               for name, expected in contract["synthetic"].items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
