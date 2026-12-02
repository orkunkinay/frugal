#!/usr/bin/env python3
"""Run offline benchmarks and re-evaluate the recorded Ambleout replay."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import hashlib
from pathlib import Path
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.cost import prices
from engine.data import as_json, load, number
from engine.discovery import scan
from engine.imports import vercel_snapshot
from engine.measurement import measurement
from engine.model import simulate
from engine.policy import check
from runtime.governor import Governor

FIXTURES = ROOT / "benchmarks" / "fixtures"
AS_OF = "2026-11-30"


def detector():
    labels = load(FIXTURES / "labels.json")
    results = {}
    times = []
    for fixture, labels_for_repo in sorted(labels.items()):
        expected = {tuple(label) for label in labels_for_repo}
        for _ in range(5):
            start = perf_counter_ns()
            report = scan(FIXTURES / fixture)
            times.append((perf_counter_ns() - start) // 1000)
        actual = {(item["path"], item["rule"]) for item in report["findings"]}
        results[fixture] = dict(tp=len(expected & actual), fp=len(actual - expected),
                                fn=len(expected - actual), files=report["files"],
                                false_positives=sorted(actual - expected), false_negatives=sorted(expected - actual))
    return dict(by_fixture=results, median_scan_us=median(times))


def serve(ids, cached):
    cache = {}
    bytes_out = 0
    invocations = 0
    output = hashlib.sha256()
    for item in ids:
        if item not in cache:
            result = as_json({"id": item, "name": "catalog-item", "padding": "x" * 1000}).encode()
            bytes_out += len(result)
            invocations += 1
            if cached:
                cache[item] = result
        else:
            result = cache[item]
        output.update(result)
    return dict(invocations=invocations, bytes_out=bytes_out, checksum=output.hexdigest())


def simulation(profiles):
    typical = [index % 40 for index in range(1000)]
    spike = list(range(1000))  # New keys. Reusing the trained cache fraction misses this shift.
    before = serve(typical, False)
    cached = serve(typical, True)
    cold = serve(spike, True)
    assert before["checksum"] == cached["checksum"]
    assert cold["checksum"] == serve(spike, False)["checksum"]

    expected_hit = Decimal(1) - Decimal(cached["invocations"]) / len(typical)
    expression = "requests * (1 - hit_fraction) * bytes_per_response / 1000000000"
    model = dict(version=1, scope="synthetic", currency="USD", accounts={"web": "vercel-hobby"},
                 variables={"requests": dict(value=len(typical), evidence="measured", source="Synthetic replay"),
                            "hit_fraction": dict(value=expected_hit, evidence="measured", source="Warm key mix"),
                            "bytes_per_response": dict(value=Decimal(cached["bytes_out"]) / cached["invocations"],
                                                       evidence="measured", source="Warm response mean")},
                 terms=[dict(meter="web/origin_gb", unit="GB", expression=expression, source="Catalog origin")],
                 scenarios={"stress": {"hit_fraction": 0}})
    report = simulate(model, profiles, AS_OF)
    point = report["scenarios"]["expected"]["usage"]["web/origin_gb"]["value"] * 10**9
    stress = report["scenarios"]["stress"]["usage"]["web/origin_gb"]["value"] * 10**9
    return dict(expression=expression, before=before, cached=cached, cold=cold,
                expected_bytes=point, stress_bytes=stress,
                in_sample_absolute_percent_error=abs(point - cached["bytes_out"]) * 100 / cached["bytes_out"],
                reused_estimate_cold_percent_error=abs(point - cold["bytes_out"]) * 100 / cold["bytes_out"])


def guard_bench():
    config = dict(version=1, start=100, end=200, budget={"tokens": 1000}, reserve={"tokens": 0},
                  burst={"tokens": 1000}, operations={"work": {
                      "call": {"priority": "optional", "cost": {"tokens": 10}}
                  }})
    attempt_count = 250
    timings = []
    for _ in range(3):
        with TemporaryDirectory() as temp:
            governor = Governor(Path(temp) / "ledger.sqlite3", config, clock=lambda: 120)
            start = perf_counter_ns()
            with ThreadPoolExecutor(max_workers=12) as executor:
                results = list(executor.map(lambda i: governor.admit("work", str(i)), range(attempt_count)))
            timings.append((perf_counter_ns() - start) // 1000)
            accepted = sum(result.status == "admitted" for result in results)
            assert accepted == 100
    return dict(attempt_count=attempt_count, workers=12, repetitions=3, admitted=100, deferred=150,
                configured_units=1000, overshoot_units=0, median_batch_us=median(timings))


def replay_snapshot(workload, row):
    try:
        requests, invocations, hits = (number(row[key]) for key in ("requests", "invocations", "cdnHits"))
    except (TypeError, ValueError):
        raise ValueError("replay counts must be whole nonnegative numbers") from None
    if any(value != value.to_integral_value() for value in (requests, invocations, hits)):
        raise ValueError("replay counts must be whole nonnegative numbers")
    skipped = int(requests) - int(invocations) - int(hits)
    if skipped < 0:
        raise ValueError("classified replay responses exceed requests")
    cache_share = (hits / requests).quantize(Decimal("1e-12")) if requests else None
    return measurement({
        "version": 1, "scope": "local-serving-replay", "workload": workload,
        "source": "Ambleout archived local HTTP replay with simulated CDN",
        "usage": {"origin": {"value": row["fotBytes"], "unit": "bytes"},
                  "invocations": {"value": invocations, "unit": "count"},
                  "requests": {"value": requests, "unit": "count"},
                  "responses_skipped": {"value": skipped, "unit": "count"},
                  "cache": {"value": cache_share, "unit": "ratio"}},
    })


def ambleout(profiles):
    artifact = load(FIXTURES / "ambleout" / "replay.json")
    policy = load(FIXTURES / "ambleout" / "frugal.json")
    comparison = dict(version=1, scope=policy["scope"], match={"requests": "count", "responses_skipped": "count"}, constraints=[
        dict(id="origin-growth", metric="origin", unit="bytes", op="max_increase", limit=0),
    ])
    results = {}
    for workload, row in artifact["variants"]["baseline"].items():
        before = replay_snapshot(workload, row)
        after = replay_snapshot(workload, artifact["variants"]["current"][workload])
        failure = check(policy, before, as_of=AS_OF)
        pass_result = check(policy, after, as_of=AS_OF)
        assert not failure["pass_"] and pass_result["pass_"]
        results[workload] = {
            "before": row,
            "after": artifact["variants"]["current"][workload],
            "before_policy": failure["pass_"],
            "after_policy": pass_result["pass_"],
            "equal_request_count": before["usage"]["requests"] == after["usage"]["requests"],
            "response_accounting": {"baseline_skipped": before["usage"]["responses_skipped"]["value"],
                                    "candidate_skipped": after["usage"]["responses_skipped"]["value"]},
            "origin_regression": check(comparison, after, before, as_of=AS_OF)["checks"][0],
        }
    model = simulate(load(FIXTURES / "ambleout" / "workload.json"), profiles, AS_OF)
    forecasts = {name: scenario["usage"] for name, scenario in model["scenarios"].items()}
    return dict(replay=results, modeled_listing_usage=forecasts,
                live_baseline=vercel_snapshot(load(FIXTURES / "ambleout" / "vercel.json")))


def main():
    profiles = prices(load(ROOT / "pricing" / "catalog.json"))
    output = dict(detection=detector(), simulation=simulation(profiles), runtime=guard_bench(),
                  ambleout=ambleout(profiles), agent_trials=dict(A="unrun", B="unrun", C="unrun"))
    print(as_json(output))


if __name__ == "__main__":
    main()
