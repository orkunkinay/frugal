"""Find relevant archived lessons without bringing old advice back into active memory."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import read_git, run
from benchmarks.rsi_historical_lookup import save
from engine.data import as_json, load
from scripts import rsi

SUITE = "bounded-archived-lesson-search"
PROTOCOL = "rsi/archived-lesson-search-protocol-v1.json"
HARNESS = "benchmarks/rsi_archived_lesson_search.py"
INPUTS = ("benchmarks/rsi_historical_lookup.py",)
MEMORY = "rsi/knowledge.json"


def lesson(text, *tags, status="validated", **fields):
    return dict(lesson=text, status=status, tags=tags, **fields)


def prepare(root, name):
    read_git(root, "init", "-q")
    (root / "rsi").mkdir()
    older = save(root, MEMORY, "entries", {
        "retired": lesson("Old recommendation", "caching", status="validated"),
        "live": lesson("Old active copy", "caching"),
    })
    if name == "bytes":
        for fill in ("a", "b", "c", "d"):
            save(root, MEMORY, "entries", {}, padding=fill * 1200000)
        save(root, MEMORY, "entries", {"live": lesson("Active version", "caching")})
        return {"retired": older}
    if name == "malformed":
        path = root / MEMORY
        path.write_text("{broken", encoding="utf-8")
        read_git(root, "add", MEMORY)
        read_git(root, "-c", "user.name=Fixture", "-c", "user.email=local@example.invalid",
                 "-c", "commit.gpgsign=false", "commit", "-m", "Save malformed fixture")
        recent = save(root, MEMORY, "entries", {"recent": lesson("Known before the gap", "caching")})
        path.write_text(as_json(dict(version=1, entries={"live": lesson("Current advice", "caching")})))
        return {"recent": recent}
    latest = save(root, MEMORY, "entries", {
        "retired": lesson("Later outcome", "caching", status="rejected"),
        "strategy": lesson("A large historical guide " * 30, "caching", "pricing", raw_fixture="PRIVATE_SYNTHETIC_MARKER"),
        "latest": lesson("Short archive", "caching", conditions="Measured scope only."),
        "noise": lesson("Different work", "scheduling"),
    })
    save(root, MEMORY, "entries", {"live": lesson("Current advice", "caching", status="conditional")})
    return dict(retired=latest, strategy=latest, latest=latest)


def measure(contract):
    select = getattr(rsi, "retrieve_archived", None)
    results = {}
    with TemporaryDirectory() as temporary:
        root = Path(temporary).resolve()
        for name in contract["scenarios"]:
            repo = root / name
            repo.mkdir()
            revisions = prepare(repo, name)
            path = repo / MEMORY
            knowledge = load(path)
            active = [item["id"] for item in rsi.retrieve(knowledge, ("caching", "pricing"), 3)]
            if select is None:
                results[name] = dict(active=active, archive=None)
                continue
            calls = []

            def git(*args, input=None):
                calls.append(args[0])
                return read_git(repo, *args, input=input)

            tags = ("absent",) if name == "no-matches" else ("caching", "pricing")
            statuses = ("validated",) if name in ("validated", "budget") else ()
            revision_limit = 1 if name == "revision" else 32
            byte_budget = 250 if name == "budget" else None
            with patch.object(rsi, "ROOT", repo), patch.object(rsi, "git", side_effect=git):
                report = select(path, knowledge, tags, limit=3, statuses=statuses, lesson_bytes=byte_budget,
                                revision_limit=revision_limit)
            lessons = report["lessons"]
            history = report["history"]
            archive = dict(ids=[item["id"] for item in lessons], statuses=[item["status"] for item in lessons],
                           known_revisions=all(revisions[item["id"]] == item["historical_commit"] for item in lessons),
                           private="PRIVATE_SYNTHETIC_MARKER" not in as_json(report),
                           history=history["reason"], snapshots=history["scanned"], calls=calls,
                           small=history["loaded_bytes"] <= 4 * 1024 * 1024,
                           fit=byte_budget is None or len(as_json(lessons).encode("ascii")) <= byte_budget)
            results[name] = dict(active=active, archive=archive)
    return results


def compare(rows, prior, contract):
    for name, targets in contract["expected"].items():
        row, before = rows[name], prior[name]
        archive = row["archive"]
        if (row["active"] != before["active"] or before["archive"] is not None
                or any(archive[key] != value for key, value in targets.items())
                or not all(archive[key] for key in ("known_revisions", "private", "small", "fit"))
                or archive["calls"] != ["log", "cat-file", "cat-file"]):
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__, inputs=INPUTS)
