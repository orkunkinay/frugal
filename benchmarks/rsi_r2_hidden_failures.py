"""Replay documented R2 failure charges alongside incomplete access logs."""

from collections import Counter
from hashlib import sha256
from pathlib import Path
from random import Random
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from engine.data import as_json
from engine.r2 import access_log_snapshot

SUITE = "r2-hidden-failure-charge-evidence"
PROTOCOL = "rsi/r2-hidden-failures-protocol-v1.json"
HARNESS = "benchmarks/rsi_r2_hidden_failures.py"
SUCCESS = ("PutObject", 200, None, "a")
CONFLICT = ("PutObject", 412, "PreconditionFailed", "a")
DIGEST = ("PutObject", 400, "BadDigest", "a")
AUTH = ("PutObject", 403, "SignatureDoesNotMatch", "free")
DENIED = ("PutObject", 403, "AccessDenied", "free")
UNAUTHORIZED = ("PutObject", 401, "Unauthorized", "free")
UNKNOWN_CHARGED = ("PutObject", 503, "ProviderUpdate", "a")
UNKNOWN_FREE = ("PutObject", 429, "ProviderUpdate", "free")
VERIFY = ("HeadObject", 200, None, "b")


def workloads(name):
    if name == "same-bucket-contention":
        yield [SUCCESS, *([CONFLICT] * 15), *([VERIFY] * 15)], 5
    elif name == "auth-heavy":
        yield [SUCCESS, AUTH, DENIED, UNAUTHORIZED] * 4, 4
    elif name == "provider-policy-explicit":
        yield [SUCCESS, CONFLICT, DIGEST, AUTH], 2
    elif name == "ambiguous-failures":
        yield [SUCCESS, UNKNOWN_CHARGED, UNKNOWN_FREE], 1
    elif name == "unrecognized-error-code":
        yield [SUCCESS, ("PutObject", 412, "OtherCondition", "a"),
               ("GetObject", 403, "UnknownReason", "free")], 1
    elif name == "unexpected-action":
        yield [("GetObject", 412, "PreconditionFailed", "b"),
               ("CopyObject", 400, "BadDigest", "a")], 0
    elif name == "empty":
        yield [], 0
    else:
        rng = Random(218875)
        vocabulary = [SUCCESS, CONFLICT, DIGEST, AUTH, DENIED, UNAUTHORIZED, UNKNOWN_CHARGED, UNKNOWN_FREE, VERIFY]
        for _ in range(100):
            events = [rng.choice(vocabulary) for _ in range(rng.randint(3, 100))]
            cap = rng.randint(0, len(events) // 2)
            yield events, cap


def logged_class_a(events):
    visible = [dict(action=action, interface="S3", status=status, response_content_length=None)
               for action, status, _, _ in events if status < 400]
    snapshot = access_log_snapshot(dict(version=1, account="storage", scope="synthetic-replay", events=visible,
        window=dict(start="2026-12-01T00:00:00Z", end="2026-12-02T00:00:00Z")))
    return snapshot["action_classes"]["class_a"]


def evaluate(name):
    try:
        from benchmarks.fixtures.r2_failure_evidence import review_failures
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.r2_failure_evidence":
            raise
        review_failures = None
    expected, rows = [], []
    resolved, lower_sound, missing_a = 0, 0, 0
    for events, cap in workloads(name):
        # Ground truth encodes the fixture's selected outcome, including some undocumented cases.
        summary = Counter(event[3] for event in events)
        visible = logged_class_a(events)
        assert visible == sum(status < 400 and kind == "a" for _, status, _, kind in events)
        exact_breach = summary["a"] > cap
        expected.append([visible, summary["a"], summary["b"], summary["free"], len(events), cap])
        missing_a += visible <= cap < summary["a"]
        if review_failures is not None:
            failures = [(action, status, code) for action, status, code, _ in events if status >= 400]
            assessed = review_failures(failures)
            known_a = visible + assessed["documented_class_a"]
            known_breach = known_a > cap
            lower_sound += known_a <= summary["a"] and (not known_breach or exact_breach)
            resolved += visible <= cap < known_a
            if name != "seeded":
                rows.append(dict(logged_class_a=visible, class_a_truth=summary["a"], quota=cap,
                                 known_class_a=known_a, proven_breach=known_breach, failure_evidence=assessed))
    floor = None if review_failures is None else dict(resolved=resolved, lower_sound=lower_sound, examples=rows)
    return dict(cases=len(expected), outcomes=sha256(as_json(expected).encode()).hexdigest(),
                access_logs_missed=missing_a, floor=floor)


def measure(contract):
    return {name: evaluate(name) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    return (all(dict(row, floor=None) == baseline[name] and row["floor"]["lower_sound"] == row["cases"]
                for name, row in rows.items()) and all(
                rows[name]["floor"]["examples"] == [expected] for name, expected in contract["expected"].items())
            and rows["seeded"]["cases"] == contract["trials"]
            and rows["seeded"]["floor"]["resolved"] >= contract["minimum_resolved"]
            and rows["seeded"]["floor"]["resolved"] < rows["seeded"]["access_logs_missed"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
