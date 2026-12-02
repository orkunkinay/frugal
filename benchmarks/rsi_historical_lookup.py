"""Recover saved decisions and lessons without a receipt or a history rewrite."""

from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import read_git, run
from engine.data import as_json, decode_json
from scripts import rsi

SUITE = "bounded-historical-rsi-lookup"
PROTOCOL = "rsi/historical-lookup-protocol-v1.json"
HARNESS = "benchmarks/rsi_historical_lookup.py"


def save(root, path, group, items, *, compact=False, padding=None):
    document = dict(version=1, **{group: items})
    if padding is not None:
        document["padding"] = padding
    text = as_json(document)
    (root / path).write_text(" ".join(text.splitlines()) if compact else text)
    read_git(root, "add", path)
    read_git(root, "-c", "user.name=Fixture", "-c", "user.email=local@example.invalid",
             "-c", "commit.gpgsign=false", "commit", "-m", "Save local fixture")
    return revision(root)


def revision(root):
    return read_git(root, "rev-parse", "HEAD").decode().strip()


def fixture(root):
    read_git(root, "init", "-q")
    (root / "rsi").mkdir()
    state = "rsi/state.json"
    memory = "rsi/knowledge.json"
    cases = {
        "active": ("decision", state, "live", 32, None),
        "queued": ("decision", state, "pending", 32, None),
        "recent": ("decision", state, "ended", 32, None),
        "older": ("decision", state, "older", 32, None),
        "limit": ("decision", state, "older", 2, None),
        "absent": ("decision", state, "missing", 32, None),
        "previously-queued": ("decision", state, "abandoned", 32, None),
        "lesson": ("lesson", memory, "local-pattern", 32, None),
        "byte-limit": ("decision", "rsi/oversized-history.json", "large-history", 32, None),
    }
    prior = save(root, state, "hypotheses", {
        "older": {"status": "accepted", "hypothesis": "older research"},
        "ended": {"status": "accepted", "hypothesis": "superseded"},
        "abandoned": {"status": "queued", "hypothesis": "never completed"},
    }, compact=True)
    current = save(root, state, "hypotheses", {"ended": {"status": "rejected", "hypothesis": "latest outcome"}})
    resulting = save(root, memory, "entries", {"local-pattern": {"status": "conditional", "lesson": "old lesson"}})
    save(root, memory, "entries", {"unrelated": {"status": "validated", "lesson": "local-pattern"}})
    save(root, state, "hypotheses", {"retired": {"status": "accepted", "hypothesis": "ended"}})
    save(root, state, "hypotheses", {"live": {"status": "accepted", "hypothesis": "seen at HEAD"}})
    save(root, state, "hypotheses", {})
    # Working tree data wins for active records, even when no matching Git blob exists.
    (root / state).write_text(as_json(dict(version=1, hypotheses={
        "live": {"status": "accepted", "hypothesis": "active edits"},
        "pending": {"status": "queued", "hypothesis": "future trial"},
    })))
    big = "rsi/oversized-history.json"
    large_revision = save(root, big, "hypotheses",
                          {"large-history": {"status": "accepted", "hypothesis": "older research"}})
    for byte in "abcd":
        save(root, big, "hypotheses", {}, padding=byte * 1200000)
    cases["recent"] = (*cases["recent"][:4], current)
    cases["older"] = (*cases["older"][:4], prior)
    cases["lesson"] = (*cases["lesson"][:4], resulting)
    cases["byte-limit"] = (*cases["byte-limit"][:4], large_revision)
    return cases


def manual(call, root, kind, path, key, limit):
    collection = "hypotheses" if kind == "decision" else "entries"
    entry = decode_json((root / path).read_bytes())[collection].get(key)
    if entry is not None:
        return "active", entry, None
    commits = call("log", "--first-parent", "--full-history", f"--max-count={limit}",
                   "--format=%H", "--", path).decode().splitlines()
    for commit in commits:
        result = decode_json(call("show", f"{commit}:{path}"))[collection].get(key)
        if result is not None and result["status"] != "queued":
            return "historical", result, commit
    return "unavailable", None, None


def evaluate(root, name, setup, candidate):
    kind, path, key, limit, expected_revision = setup
    calls = []

    def call(*args, input=None):
        calls.append(args[0])
        return read_git(root, *args, input=input)

    status, entry, commit = manual(call, root, kind, path, key, limit)
    previous = dict(status=status, record_status=entry["status"] if entry is not None else None,
                    message=(entry.get("hypothesis", entry.get("lesson")) if entry is not None else None),
                    revision_valid=commit is not None and commit == expected_revision, calls=len(calls))
    result = None
    if candidate is not None:
        calls.clear()
        with patch.object(rsi, "ROOT", root), patch.object(rsi, "git", side_effect=call):
            observed = candidate(root / path, kind, key, limit)
        entry, history = observed.get("record"), observed.get("history", {})
        result = dict(status=observed["status"], record_status=entry["status"] if entry is not None else None,
                      message=(entry.get("hypothesis", entry.get("lesson")) if entry is not None else None),
                      revision_valid=history.get("commit") is not None and history["commit"] == expected_revision,
                      calls=len(calls), reason=history.get("reason"))
    return dict(manual=previous, lookup=result)


def measure(contract):
    with TemporaryDirectory() as directory:
        root = Path(directory).resolve()
        cases = fixture(root)
        candidate = getattr(rsi, "lookup", None)
        return {name: evaluate(root, name, cases[name], candidate) for name in contract["scenarios"]}


def compare(rows, baseline, contract):
    for name, target in contract["expected"].items():
        row, old = rows[name], baseline[name]
        result = row["lookup"]
        if result is None or old["lookup"] is not None or row["manual"] != old["manual"]:
            return False
        controls = [result[key] for key in ("status", "record_status", "message", "revision_valid", "calls", "reason")]
        if controls != target:
            return False
    return all(rows[name]["lookup"]["calls"] < baseline[name]["manual"]["calls"]
               for name in contract["fewer_git_processes"])


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
