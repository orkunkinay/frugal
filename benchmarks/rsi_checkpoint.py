"""Exercise checkpoint replacement and archive integrity under controlled failures."""

import argparse
import hashlib
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.rsi_archive import REPORT, fixture
from engine.data import as_json, load
from scripts import rsi

PROTOCOL = "rsi/checkpoint-protocol-v1.json"
HARNESS = "benchmarks/rsi_checkpoint.py"
EXPECTED = {
    "closed-replace": dict(completed=True, original=False, leftover=0),
    "replace-failure": dict(completed=False, original=True, leftover=0),
    "outside-checkout": dict(rejected=True, unchanged=True, lock_exists=False),
    "corrupt-evidence": dict(rejected=True, unchanged=True),
}


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args], stderr=subprocess.DEVNULL, timeout=15)


def replace(name, root):
    path = root / "state.json"
    path.write_text("previous")
    actual_file, actual_replace = rsi.tempfile.NamedTemporaryFile, Path.replace
    handles = []

    def open_checkpoint(*args, **kwargs):
        stream = actual_file(*args, **kwargs)
        handles.append(stream)
        return stream

    def sharing_check(source, target):
        if name == "replace-failure" or not handles[-1].file.closed:
            raise PermissionError("controlled file-sharing error")
        return actual_replace(source, target)

    completed = False
    with patch("scripts.rsi.tempfile.NamedTemporaryFile", new=open_checkpoint), patch("pathlib.Path.replace", new=sharing_check):
        try:
            rsi.replace_document(path, {"version": 1})
            completed = True
        except PermissionError:
            pass
    return dict(completed=completed, original=path.read_text() == "previous", leftover=len(list(root.iterdir())) - 1)


def archive(name, folder):
    root = folder / "checkout"
    root.mkdir()
    path, filename, kind, collection, selection = fixture(root, "committed-decision")
    outside = name == "outside-checkout"
    if outside:
        target = folder / "external.json"
        target.write_bytes(path.read_bytes())
        path = target
    else:
        artifact = root / REPORT
        artifact.write_bytes(b"invalid report data")
        current = load(path)
        current[collection]["chosen"]["evidence_sha256"] = hashlib.sha256(artifact.read_bytes()).hexdigest()
        path.write_text(as_json(current))
        git(root, "add", filename, REPORT)
        git(root, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "-m", "Commit malformed evidence fixture")
    data = path.read_bytes()
    rejected = False
    with patch("scripts.rsi.ROOT", new=root):
        try:
            rsi.archive(path, kind, selection)
        except (ValueError, KeyError, subprocess.SubprocessError):
            rejected = True
    result = dict(rejected=rejected, unchanged=path.read_bytes() == data)
    if outside:
        result["lock_exists"] = path.with_name(f".{path.name}.lock").exists()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--anchor", required=True)
    parser.add_argument("--baseline-only", action="store_true")
    args = parser.parse_args()
    anchor = git(ROOT, "rev-parse", "--verify", "--end-of-options", args.anchor + "^{commit}").decode().strip()
    digest = hashlib.sha256()
    for path in (PROTOCOL, HARNESS, "benchmarks/rsi_archive.py"):
        frozen = git(ROOT, "show", f"{anchor}:{path}")
        if frozen != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner differs from its anchor")
        if path in (PROTOCOL, HARNESS):
            digest.update(frozen)
    names = load(ROOT / PROTOCOL)["suites"]["checkpoint-lifecycle"]["scenarios"]
    started = perf_counter()
    rows = {}
    for name in names:
        with TemporaryDirectory() as directory:
            trial = replace if name in {"closed-replace", "replace-failure"} else archive
            observed = trial(name, Path(directory).resolve())
        rows[name] = dict(observed=observed, expected=EXPECTED[name])
    passed = None if args.baseline_only else all(row["observed"] == row["expected"] for row in rows.values())
    print(as_json(dict(version=1, suite="checkpoint-lifecycle", protocol_anchor=anchor, protocol_digest=digest.hexdigest(),
                       candidate_base=git(ROOT, "rev-parse", "HEAD").decode().strip(),
                       candidate_dirty=bool(git(ROOT, "status", "--porcelain", "--untracked-files=no")),
                       elapsed_ms=round((perf_counter() - started) * 1000), rows=rows, passed=passed)))


if __name__ == "__main__":
    main()
