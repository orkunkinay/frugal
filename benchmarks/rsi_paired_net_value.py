"""Compare paired net value with the previous envelope across regimes."""

from decimal import localcontext
from fractions import Fraction
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run
from engine.data import as_json
from scripts.rsi import net_value

SUITE = "paired-net-value-scenarios"
PROTOCOL = "rsi/paired-net-value-protocol-v1.json"
HARNESS = "benchmarks/rsi_paired_net_value.py"


def interval(value):
    if isinstance(value, tuple):
        return dict(low=value[0], high=value[1])
    return None if value is None else dict(low=value, high=value)


def costs(baseline, candidate, operating=0, *, experiment=0, implementation=0, maintenance=0):
    return dict(baseline=interval(baseline), candidate=interval(candidate), overhead={key: interval(value)
                for key, value in dict(operating=operating, experiment=experiment,
                                       implementation=implementation, maintenance=maintenance).items()})


def single(document):
    return dict(document, **costs((100, 1000), (65, 730), (15, 60)))


def fixture(name, document):
    rows = {"quiet": costs(100, 65, 15), "busy": costs(1000, 730, 60)}
    if name == "mixed":
        rows["busy"] = costs(1000, 975, 60)
    elif name == "no-upside":
        rows = {"quiet": costs(100, 90, 10), "busy": costs(1000, 980, 30)}
    elif name == "unknown-overhead":
        rows["busy"]["overhead"]["maintenance"] = None
    elif name == "unknown-baseline":
        rows["busy"]["baseline"] = None
    elif name == "ranges":
        rows = {"quiet": costs((100, 110), (60, 65), (10, 12), experiment=2, implementation=3, maintenance=1),
                "busy": costs((200, 205), (150, 158), 15)}
    elif name == "near-zero":
        rows = {"quiet": costs("1.000000000000000000000000000001", 1)}
    elif name == "empty":
        rows = {}
    elif name == "exceeds-limit":
        rows = {f"trial-{index}": rows["quiet"] for index in range(21)}
    elif name == "invalid-name":
        rows["../unsafe"] = rows.pop("busy")
    elif name == "mixed-mode":
        document = single(document)
    if name == "legacy":
        return single(document)
    return dict(document, scenarios=rows)


def compact(report):
    def values(field):
        limit = report[field]
        return None if limit is None else [str(Fraction(limit[end])) for end in ("low", "high")]

    return [report["decision"], values("gross"), values("overhead"), values("net")]


def evaluate(name, target):
    doc = dict(version=1, currency="USD", kind="measured" if name == "measured" else "projected",
               scope="matched-fixture-demand", period="one-cycle")
    trial = fixture(name, doc)
    original = net_value(single(doc))
    digest = hashlib.sha256(as_json(original).encode()).hexdigest()
    try:
        with localcontext() as context:
            context.prec = 6
            actual = net_value(trial)
    except (ValueError, KeyError) as error:
        return dict(legacy=digest, error=str(error), correct=False, target=None)
    labeled = all(actual.get(key) == doc[key] for key in ("kind", "scope", "currency", "period"))
    if "scenarios" in trial:
        rows = actual.get("scenarios", {})
        matches = rows == {key: {field: value for field, value in net_value(dict(doc, **costs)).items()
                                 if field in ("decision", "gross", "overhead", "net")}
                           for key, costs in trial["scenarios"].items()}
    else:
        matches = actual == original
    observed = compact(actual)
    return dict(legacy=digest, error=None, correct=labeled and matches and observed == target, target=observed)


def measure(contract):
    return {name: evaluate(name, contract["targets"].get(name)) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return all(row["legacy"] == baseline[key]["legacy"] and (
        row["error"] == contract["errors"][key] if key in contract["errors"] else
        row["correct"] is True and row["target"] == contract["targets"][key]) for key, row in rows.items())


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
