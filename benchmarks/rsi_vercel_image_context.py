"""Select Vercel image guidance only for relevant scan evidence or an explicit topic."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.discovery import scan
from engine.data import as_json
from scripts.rsi import retrieve_from_scan

SUITE = "guided-vercel-image-context"
PROTOCOL = "rsi/vercel-image-context-protocol-v1.json"
HARNESS = "benchmarks/rsi_vercel_image_context.py"


def lesson(tags, required=None):
    row = dict(tags=tags, status="validated", lesson="local guidance fixture")
    if required:
        row["requires_evidence_topics"] = required
    return row


KNOWLEDGE = dict(version=1, entries={
    "general-vercel": lesson(["vercel"]),
    "image-evidence": lesson(["vercel", "images", "vercel-images", "caching"], ["vercel-images", "images"]),
    "schedules": lesson(["vercel", "scheduling"], ["scheduling"]),
})


def observed_repo(images):
    with TemporaryDirectory(prefix="frugal-image-context-") as path:
        root = Path(path)
        (root / "vercel.json").write_text(as_json(dict(images=images)), encoding="utf-8")
        return scan(root)


def case(name):
    tags = []
    budget = None
    report = dict(version=1, scope="repository", providers=["vercel"], findings=[])
    limit = 3
    if name in {"native", "small-context", "explicit-other"}:
        report = observed_repo(dict(sizes=[640], qualities=[70], formats=["image/webp"]))
        limit = 1
        if name == "explicit-other":
            tags = ["scheduling"]
        if name == "small-context":
            budget = 2
    elif name == "unsupported":
        report = observed_repo(dict(sizes=[False], formats=["image/webp"]))
    elif name == "explicit-image":
        tags = ["images"]
        limit = 1
    elif name == "other-provider":
        report = observed_repo(dict(sizes=[640]))
        report["providers"] = ["cloudflare"]
    elif name == "relative-pattern-only":
        report["vercel_image_optimization"] = [dict(path="vercel.json", local_pattern_count=2)]
    elif name == "unrelated-path":
        report["vercel_image_optimization"] = [dict(path="other.json", widths=[320])]
    elif name == "generic-code-transform":
        report["findings"] = [{"rule": "image-transform"}]
    elif name == "unattributed-trace":
        report = dict(version=1, scope="static-imports", services=["vercel"], findings=[],
                      vercel_image_optimization=[dict(path="vercel.json", widths=[320])])
    elif name == "nested":
        report["vercel_image_optimization"] = [dict(path="web/vercel.json", widths=[320])]
        limit = 1
    answer = retrieve_from_scan(KNOWLEDGE, report, tags, limit, lesson_bytes=budget)
    return [answer["tags"], [row["id"] for row in answer["lessons"]]]


def measure(contract):
    return {name: case(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (rows == contract["expected"]
            and all(rows[name] == baseline[name] for name in contract["unchanged"])
            and baseline["native"] == [["vercel"], ["general-vercel"]])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=("engine/vercel_images.py",))
