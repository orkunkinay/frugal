"""Check that stale meter diagnostics preserve existing forecast uncertainty."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from time import perf_counter

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load
from engine.measurement import forecast

PROTOCOL = "rsi/stale-meter-protocol-v1.json"
HARNESS = "benchmarks/rsi_stale_meter.py"
KEY = "app/egress"


def sample(day, sent=None, unit="MB", complete=True):
    usage = {"app/reads": {"unit": "count", "value": 10 * day}}
    if sent is not None:
        usage[KEY] = {"unit": unit, "value": sent}
    return dict(through=f"2026-11-{day:02}", complete=complete, usage=usage)


def fixture(name):
    points = [sample(2, 12), sample(3, 20), sample(6)]
    observation = {"through": "2026-11-03", "unit": "MB", "value": "20", "age_days": 3}
    warning = None
    if name == "last-zero":
        points = [sample(2, 0), sample(3, 0), sample(6)]
        observation["value"] = "0"
    elif name == "recent-provisional":
        points.append(sample(7, 120, complete=False))
    elif name == "unit-conflict":
        points[0] = sample(2, 12, "GB")
        warning, observation = "unit-inconsistency", None
    elif name == "falling-counter":
        points[0] = sample(2, 21)
        warning, observation = "decreasing-counter", None
    elif name == "never-observed":
        points = [sample(2), sample(3), sample(6)]
        observation = None
    elif name == "current-meter":
        points[2] = sample(6, 40)
        observation = None
    model = dict(version=1, scope="fixture", source="synthetic", start="2026-11-01", end="2026-12-01",
                 points=points, limits={KEY: {"unit": "MB", "value": 100}}, coverage="complete",
                 accounts={"app": "synthetic"}, billable_meters={KEY: "MB", "app/reads": "count"},
                 currency="USD", budget=100)
    profiles = {"synthetic": {"currency": "USD", "retrieved": "2026-11-01", "fixed": 1,
                 "sources": ["Frozen synthetic tariff"],
                 "meters": {meter: {"unit": unit, "tiers": [{"up_to": None, "price": 1}]}
                            for meter, unit in {"egress": "MB", "reads": "count"}.items()}}}
    return model, profiles, observation, warning


def evaluate(name):
    model, profiles, expected, warning = fixture(name)
    result = forecast(model, profiles, "2026-11-08")
    meter = result["meters"][KEY]
    latest = meter.pop("last_observed", None)
    issue = meter.pop("history_warning", None)
    return dict(observed=latest, expected=expected, warning=issue, expected_warning=warning,
                status=meter["status"], has_current="current" in meter,
                current_estimate=KEY in result["projected"]["expected"],
                budget=result["budget"]["status"]["expected"],
                digest=hashlib.sha256(as_json(result).encode()).hexdigest())


def git(*args):
    return subprocess.check_output(["git", "-C", str(ROOT), *args], timeout=15)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git("rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS):
        frozen = git("show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["stale-meter-observation"]["scenarios"]
    started = perf_counter()
    rows = {name: evaluate(name) for name in names}
    passed = None
    if not args.baseline_only:
        baseline = load(ROOT / "rsi/evidence/stale-meter-observation-baseline.json")["rows"]
        passed = all(as_json(row["observed"]) == as_json(baseline[name]["expected"])
                     and row["warning"] == baseline[name]["expected_warning"]
                     and row["digest"] == baseline[name]["digest"]
                     for name, row in rows.items())
    print(as_json(dict(version=1, suite="stale-meter-observation", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git("rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git("status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
