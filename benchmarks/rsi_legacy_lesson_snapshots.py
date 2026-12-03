"""Recover valid lessons behind a historical snapshot above the current active cap."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import read_git, run
from benchmarks.rsi_archived_lesson_search import MEMORY, lesson
from benchmarks.rsi_historical_lookup import save
from engine.data import load
from scripts import rsi

SUITE = "support-larger-legacy-lesson-snapshots"
PROTOCOL = "rsi/legacy-lesson-snapshot-protocol-v1.json"
HARNESS = "benchmarks/rsi_legacy_lesson_snapshots.py"
INPUTS = ("benchmarks/rsi_archived_lesson_search.py", "benchmarks/rsi_historical_lookup.py")


def read(root, *, search=True):
    path = root / MEMORY
    memory = load(path)
    steps = []

    def git(*args, input=None):
        steps.append(args[0])
        return read_git(root, *args, input=input)

    try:
        with patch.object(rsi, "ROOT", root), patch.object(rsi, "git", side_effect=git):
            result = (rsi.retrieve_archived(path, memory, ["pricing"], limit=3) if search
                      else rsi.lookup(path, "lesson", "old", 3))
    except ValueError:
        return {"error": "invalid-active-count", "git": steps}
    if not search:
        return dict(state=result["status"], found=result["id"], scanned=result["history"]["scanned"], git=steps)
    return dict(ids=[item["id"] for item in result["lessons"]], reason=result["history"]["reason"],
                scanned=result["history"]["scanned"], git=steps)


def measure(contract):
    rows = {}
    with TemporaryDirectory() as temporary:
        for name in contract["scenarios"]:
            repo = Path(temporary).resolve() / name
            (repo / "rsi").mkdir(parents=True)
            read_git(repo, "init", "-q")
            save(repo, MEMORY, "entries", {"old": lesson("Older price finding", "pricing")})
            large = {f"topic-{index}": lesson("Unrelated fixture", "storage") for index in range(64)}
            large["retired"] = lesson("Later price finding", "pricing")
            save(repo, MEMORY, "entries", large)
            if name != "active-cap":
                save(repo, MEMORY, "entries", {"current": lesson("Active price note", "pricing")})
            if name == "malformed":
                (repo / MEMORY).write_text("{broken", encoding="utf-8")
                read_git(repo, "add", MEMORY)
                read_git(repo, "-c", "user.name=Fixture", "-c", "user.email=local@example.invalid",
                         "-c", "commit.gpgsign=false", "commit", "-m", "Store unreadable fixture")
                save(repo, MEMORY, "entries", {"current": lesson("Working price note", "pricing")})
            rows[name] = read(repo, search=name != "exact-lookup")
    return rows


def compare(rows, prior, contract):
    return rows == contract["expected"] and prior == contract["prior"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
