"""Compare early route publication checks with an independent late quality check."""

from hashlib import sha256
from importlib.util import find_spec
import json
from pathlib import Path
from random import Random
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json

SUITE = "route-publication-quality-gate"
PROTOCOL = "rsi/route-publication-gate-protocol-v1.json"
HARNESS = "benchmarks/rsi_route_publication_gate.py"
REQUIRED = ["/events/one", "/events/two", "/events/private-fixture"]
GENERATION = "catalog-7"


def envelope(keys, coverage="complete", generation=GENERATION, required=REQUIRED):
    return dict(version=1, scope="public-event-catalog",
                reference=dict(generation=GENERATION, route_keys=required),
                publication=dict(generation=generation, route_keys=keys, coverage=coverage))


def independent(document):
    reference, publication = document["reference"], document["publication"]
    expected, found = set(reference["route_keys"]), set(publication["route_keys"])
    extras = found - expected
    missing = expected - found
    coverage = publication["coverage"]
    reference_revision, generation = reference["generation"], publication["generation"]
    if extras or (coverage == "complete" and missing) or generation not in (None, reference_revision):
        return "fail"
    if generation is None or coverage != "complete":
        return "unresolved"
    return "pass"


def report(gate, document):
    if gate is None:
        return dict(status=independent(document), starts=1, details=None)
    result = gate(document)
    status = result["status"]
    return dict(status=status, starts=int(status == "pass"), details=result)


def randomized(gate, cases):
    rng = Random(5070)
    universe = [f"/events/e-{i}" for i in range(10)]
    oracle, matched, skipped = [], 0, 0
    for _ in range(cases):
        expected = rng.sample(universe, rng.randrange(len(universe) + 1))
        observed = rng.sample(universe, rng.randrange(len(universe) + 1)) if rng.randrange(4) else expected[::-1]
        coverage = rng.choice(("complete", "partial"))
        generation = rng.choice((None, GENERATION, "catalog-6", GENERATION))
        doc = envelope(observed, coverage, generation, expected)
        verdict = independent(doc)
        oracle.append(verdict)
        evidence = report(gate, doc)
        matched += evidence["status"] == verdict
        skipped += evidence["starts"] == 0
    return dict(cases=cases, parity=matched, skipped=skipped, oracle=sha256(as_json(oracle).encode()).hexdigest())


def cli(gate):
    if gate is None:
        return None
    with TemporaryDirectory() as directory:
        path = Path(directory) / "publication.json"
        rows = []
        for candidate in (envelope(REQUIRED[::-1]), envelope(REQUIRED[:-1]), envelope(REQUIRED, "partial")):
            path.write_text(as_json(candidate))
            result = subprocess.run([sys.executable, ROOT / "scripts/frugal.py", "check-route-publication", path],
                                    capture_output=True, timeout=8)
            rows.append([result.returncode, json.loads(result.stdout) == json.loads(as_json(gate(candidate)))])
    return rows


def invalid(gate):
    if gate is None:
        return None
    cases = [envelope([*REQUIRED, REQUIRED[0]]), envelope(["line\nbreak"]),
             envelope(None), envelope(["x" * 1025]), envelope(REQUIRED, "unknown"),
             envelope(REQUIRED, required=[REQUIRED[0]] * 2),
             envelope(REQUIRED, generation=True)]
    failed = 0
    for document in cases:
        try:
            gate(document)
        except ValueError:
            failed += 1
    return failed


def measure(contract):
    gate = None
    if find_spec("engine.route_publication"):
        from engine.route_publication import review_route_publication

        gate = review_route_publication
    rows = {}
    for key, (names, coverage, generation) in contract["inputs"].items():
        keys = [REQUIRED[index] if isinstance(index, int) else index for index in names]
        rows[key] = report(gate, envelope(keys, coverage, generation))
    rows["generated"] = randomized(gate, contract["trials"])
    rows["invalid"] = invalid(gate)
    rows["cli"] = cli(gate)
    return rows


def compare(rows, baseline, contract):
    if not (rows["cli"] == [[0, True], [1, True], [1, True]] and baseline["cli"] is None
            and rows["invalid"] == 7 and baseline["invalid"] is None):
        return False
    for key, expected in contract["verdicts"].items():
        row, prior = rows[key], baseline[key]
        if row["status"] != prior["status"] or [row["status"], row["starts"]] != expected or prior["starts"] != 1:
            return False
    valid = rows["reordered"]["details"]
    truncated = rows["truncated"]["details"]
    unseen = rows["incomplete"]["details"]
    generated, original = rows["generated"], baseline["generated"]
    return (generated["oracle"] == original["oracle"] and generated["parity"] == contract["trials"]
            and generated["skipped"] > 0 and original["skipped"] == 0
            and valid["output_sha256"]["public_routes"] == valid["reference_sha256"]
            and truncated["counts"]["missing"] == 1 and unseen["counts"]["missing"] is None
            and all("private-fixture" not in as_json(row) for row in rows.values()))


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
