"""Spend additional frontier work only when a cost limit is undecided."""

from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.fixtures.joint_credit_envelope import incremental_bounds
from benchmarks.fixtures.joint_credit_frontier import maximize
from benchmarks.frozen_checked import run
from benchmarks.rsi_joint_credit_frontier import named
from benchmarks.rsi_joint_marginal_credit import oracle
from engine.data import as_json

SUITE = "decision-led-joint-credit-refinement"
PROTOCOL = "rsi/contested-credit-protocol-v1.json"
HARNESS = "benchmarks/rsi_contested_credit_decision.py"
INPUTS = ("benchmarks/fixtures/joint_credit_envelope.py", "benchmarks/fixtures/joint_credit_frontier.py",
          "benchmarks/rsi_joint_credit_frontier.py", "benchmarks/rsi_joint_marginal_credit.py")


def decision(witness, upper, limit):
    return "within" if upper <= limit else "exceeds" if witness > limit else "unknown"


def case(name):
    options, flags, other, credit, old_cap = named("within-cap" if name == "short-proof" else "cutoff")
    extra = 512
    limits = {"admit": 1600, "deny": 1000, "unknown": 1595, "obvious-admit": 3190, "obvious-deny": 9,
              "no-budget": 1600, "short-proof": 55}
    if name == "obvious-deny":
        options, flags = [*options, [(0, 10)]], [*flags, False]
    if name == "short-proof":
        old_cap = 0
    if name == "no-budget":
        extra = 0
    return options, flags, other, credit, old_cap, extra, limits[name]


def evaluate(config, candidate):
    options, flags, other, credit, old_cap, extra, limit = config
    actual = oracle(options, flags, other, credit, None)[0][1]
    meters = [(flag, [min(b - a for a, b in states), max(b - a for a, b in states)],
               [min(b for _, b in states), max(b for _, b in states)])
              for states, flag in zip(options, flags, strict=True)]
    original_ceiling = incremental_bounds(meters, other, credit)[1]
    old = maximize(options, flags, other[1], credit, original_ceiling, old_cap)
    current = None if candidate is None else candidate(options, flags, other[1], credit, old, limit, extra)
    return dict(actual=actual, limit=limit, extra=extra, baseline=old,
                before=decision(old["witness"], old["upper"], limit), result=current)


def generated(trials, candidate):
    random = Random(8471)
    feasible, improved, no_extra, exhausted, base_unknown = 0, 0, 0, 0, 0
    rows = []
    for i in range(trials):
        sizes = [random.randint(1, 12) for _ in range(random.randint(3, 7))]
        options = [[(0, n), (2 * n, 2 * n)] if i % 2 else [(0, n), (n, n + 1), (n + 2, 2 * n + 3)]
                   for n in sizes]
        flags = [random.randrange(6) != 0 for _ in sizes]
        other = (0, random.randrange(6))
        credit = random.randint(0, 2 * sum(sizes))
        truth = oracle(options, flags, other, credit, None)[0][1]
        limit = max(0, truth + random.randint(-3, 3))
        config = options, flags, other, credit, random.randrange(16), random.randint(1, 320), limit
        row = evaluate(config, candidate)
        before = row["before"]
        base_unknown += before == "unknown"
        rows.append([row["actual"], limit, row["baseline"], before])
        result = row["result"]
        if result:
            verdict = decision(result["witness"], result["upper"], limit)
            correct = verdict == "unknown" or (verdict == "within") == (truth <= limit)
            feasible += (correct and row["baseline"]["witness"] <= result["witness"] <= truth
                         <= result["upper"] <= row["baseline"]["upper"] and result["work"] <= row["extra"])
            improved += before == "unknown" and verdict != "unknown"
            no_extra += before != "unknown" and result["work"] == 0
            exhausted += before == "unknown" and verdict == "unknown"
    return dict(cases=trials, feasible=feasible, resolved=improved, skip_work=no_extra,
                still_unknown=exhausted, baseline_unknown=base_unknown,
                checksum=sha256(as_json(rows).encode()).hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.contested_credit import refine
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.contested_credit":
            raise
        refine = None
    rows = {name: evaluate(case(name), refine) for name in contract["scenarios"] if name != "seeded"}
    rows["seeded"] = generated(contract["trials"], refine)
    return rows


def compare(rows, baseline, contract):
    for name, expected in contract["expected"].items():
        row, old = rows[name], baseline[name]
        if old["result"] is not None or any(row[key] != old[key] for key in ("actual", "limit", "extra", "baseline", "before")):
            return False
        result = row["result"]
        if (result is None or not result["witness"] <= row["actual"] <= result["upper"]
                or result["work"] > row["extra"] or [result["witness"], result["upper"],
                   decision(result["witness"], result["upper"], row["limit"]), result["work"] == 0] != expected):
            return False
    row, old = rows["seeded"], baseline["seeded"]
    return (row["cases"] == row["feasible"] == contract["trials"] and row["checksum"] == old["checksum"]
            and row["baseline_unknown"] == old["baseline_unknown"]
            and row["skip_work"] == row["cases"] - row["baseline_unknown"]
            and row["resolved"] >= contract["minimum_resolved"] and row["still_unknown"] >= 1)


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
