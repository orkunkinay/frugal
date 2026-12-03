"""Check offline Vercel image counters without mistaking them for invoice data."""

from decimal import Decimal
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine.imports import vercel_snapshot
from engine.measurement import measurement

SUITE = "vercel-image-observability-evidence"
PROTOCOL = "rsi/vercel-image-observability-protocol-v1.json"
HARNESS = "benchmarks/rsi_vercel_image_observability.py"
FIELDS = {
    "transformed": "vercel_image_transformation_count_count",
    "source_bytes": "vercel_image_transformation_source_size_bytes_sum",
    "optimized_bytes": "vercel_image_transformation_optimized_size_bytes_sum",
}
BILLING = ["image_cache_reads", "image_cache_writes", "image_transformations"]


def metric(name, value):
    return {"summary": [{FIELDS[name]: value}], "diagnostic": "sensitive-input-metadata"}


def case(name):
    report = dict(version=1, account="web", scope="sample-image-window", source="Reviewed synthetic exports",
                  exports={}, window={"start": "2026-12-01T00:00:00Z", "end": "2026-12-02T00:00:00Z"})
    if name in {"legacy", "mixed", "no-window", "empty-input"}:
        report["exports"] = {"edge_requests": {"summary": [{"vercel_request_count_count": 16000}]}}
    if name == "legacy":
        return report
    report["image_exports"] = {
        "transformed": metric("transformed", 1000),
        "source_bytes": metric("source_bytes", "50000000"),
        "optimized_bytes": metric("optimized_bytes", "12000000"),
    }
    if name == "zero-or-missing":
        report["image_exports"]["transformed"]["summary"] = []
        report["image_exports"]["source_bytes"]["summary"][0][FIELDS["source_bytes"]] = None
        report["image_exports"]["optimized_bytes"]["summary"][0][FIELDS["optimized_bytes"]] = 0
    elif name == "one":
        report["image_exports"] = {"transformed": metric("transformed", 9)}
    elif name == "grouped":
        report["image_exports"]["transformed"]["summary"][0]["image"] = "sensitive-asset-name"
    elif name == "time-buckets":
        row = report["image_exports"]["source_bytes"]["summary"][0]
        report["image_exports"]["source_bytes"]["summary"].append(row)
    elif name == "spoofed-cache-reads":
        report["image_exports"]["image_cache_reads"] = metric("transformed", 10000)
    elif name == "wrong-aggregation":
        report["image_exports"]["source_bytes"]["summary"] = [{"vercel_image_transformation_source_size_bytes_avg": 75}]
    elif name == "no-window":
        del report["window"]
    elif name == "empty-input":
        report["image_exports"] = {}
    elif name == "invalid-amount":
        report["image_exports"]["optimized_bytes"]["summary"][0][FIELDS["optimized_bytes"]] = -10
    return report


def render(value):
    return None if value is None else format(Decimal(value).normalize(), "f")


def sample(name):
    try:
        report = vercel_snapshot(case(name))
    except ValueError:
        return "invalid"
    observed = report.get("image_observability")
    normalized = measurement(report)
    blob = as_json(report)
    return dict(usage={key: render(item["value"]) for key, item in normalized["usage"].items()},
                image=None if observed is None else dict(
                    kind=observed["kind"], coverage=observed["coverage"],
                    metrics={key: [render(item["value"]), item["unit"]] for key, item in observed["metrics"].items()},
                    billed_unknown=sorted(key for key, value in observed["billing"].items() if value is None)),
                coverage=normalized["coverage"], private="sensitive-" not in blob)


def measure(contract):
    return {name: sample(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    if rows["legacy"] != baseline["legacy"] or rows["legacy"]["image"] is not None:
        return False
    for name, expected in contract["expected"].items():
        if expected == "invalid":
            if rows[name] != "invalid":
                return False
            continue
        target = dict(usage=expected[0], image=dict(kind="observability", coverage="partial",
                      metrics=expected[1], billed_unknown=BILLING), coverage="partial", private=True)
        if rows[name] != target:
            return False
    return baseline["image-only"] == "invalid" and baseline["mixed"]["image"] is None


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
