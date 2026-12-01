"""Evaluate queue selection against small exhaustive and larger fallback controls."""

import argparse
from statistics import median
from itertools import combinations
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter, perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from scripts.rsi import plan

PROTOCOL = "rsi/scheduler-protocol-v1.json"
HARNESS = "benchmarks/rsi_scheduler.py"


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def fixture(name):
    if name == "time-trap":
        return [(12, 6, 5), (9, 5, 5), (9, 5, 5)], (10, 10, 3)
    if name == "context-trap":
        return [(6, 2, 9), (8, 3, 4), (8, 3, 5)], (8, 9, 3)
    if name == "limit-one":
        return [(8, 2, 4), (19, 7, 4)], (8, 5, 1)
    if name == "already-optimal":
        return [(10, 2, 3), (12, 3, 2), (4, 1, 1)], (8, 9, 3)
    return [(2 * i + 1, i + 2, i + 1) for i in range(25)], (22, 25, 5)


def input_for(offers):
    return dict(hypotheses={f"h{i:02}": dict(status="queued", hypothesis="fixture",
                estimate=dict(impact_usd=score, seconds=seconds, tokens=tokens, confidence=1, generalisability=1,
                              risk="low", effort_usd=0, implementation_usd=0,
                              risk_usd=0, information_usd=0, experiment_usd=0))
                            for i, (score, seconds, tokens) in enumerate(offers)})


def score(choices):
    return sum(item["estimated_value_usd"] for item in choices)


def expected(offers, budgets, name):
    seconds, tokens, limit = budgets
    if name == "large-queue":
        selected = []
        for index, (_, duration, context) in sorted(enumerate(offers), key=lambda item: (-item[1][0] / item[1][1], item[0])):
            if len(selected) < limit and duration <= seconds and context <= tokens:
                selected.append(index)
                seconds -= duration
                tokens -= context
        return sum(offers[index][0] for index in selected)
    viable = (sum(item[0] for item in group) for count in range(limit + 1)
              for group in combinations(offers, count)
              if sum(item[1] for item in group) <= seconds and sum(item[2] for item in group) <= tokens)
    return max(viable)


def run_case(name, baseline_only):
    offers, budgets = fixture(name)
    state = input_for(offers)
    samples = []
    for _ in range(7):
        started = perf_counter_ns()
        result = plan(state, *budgets)
        samples.append(perf_counter_ns() - started)
    choice = result["choices"]
    value = score(choice)
    oracle = expected(offers, budgets, name)
    row = dict(oracle=oracle, seconds=budgets[0], tokens=budgets[1], limit=budgets[2],
               samples_us=[round(sample / 1000, 1) for sample in samples],
               median_us=round(median(samples) / 1000, 1))
    if baseline_only:
        row.update(baseline=value, baseline_choices=[item["id"] for item in choice])
    else:
        row.update(candidate=value, choice_ids=[item["id"] for item in choice],
                   seconds_used=sum(item["seconds"] for item in choice),
                   tokens_used=sum(item["tokens"] for item in choice),
                   selection=result["selection"])
        row["passes"] = (value == oracle and row["seconds_used"] <= budgets[0]
                         and row["tokens_used"] <= budgets[1] and len(choice) <= budgets[2]
                         and result["selection"] == ("greedy" if name == "large-queue" else "bounded-exact"))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        pinned = git("show", f"{anchor}:{path}")
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(pinned)
    cases = load(ROOT / PROTOCOL)["suites"]["bounded-planning"]["scenarios"]
    started = perf_counter()
    rows = {name: run_case(name, args.baseline_only) for name in cases}
    print(as_json(dict(version=1, suite="bounded-planning", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows,
                       passed=None if args.baseline_only else all(row["passes"] for row in rows.values()))))


if __name__ == "__main__":
    main()
