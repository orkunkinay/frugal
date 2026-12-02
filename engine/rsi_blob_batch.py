"""Reuse bounded immutable Git blobs across decisions in a deep audit."""

from subprocess import SubprocessError

from .data import MAX_INPUT, commit_hash
from .git_evidence import frozen_blobs

AUDIT_BLOB_BUDGET = 4 * 1024 * 1024


def checked_blobs(revisions, git):
    query = ("\n".join(revisions) + "\n").encode("ascii")
    headers = git("cat-file", "--batch-check", input=query).splitlines()
    by_revision, objects = {}, {}
    remaining = AUDIT_BLOB_BUDGET
    for revision, raw in zip(revisions, headers, strict=True):
        if raw == revision.encode("ascii") + b" missing":
            by_revision[revision] = None
            continue
        object_id, kind, size = raw.split()
        object_id = commit_hash(object_id.decode("ascii"))
        size = int(size)
        if kind != b"blob" or not 0 <= size <= MAX_INPUT:
            by_revision[revision] = None
            continue
        by_revision[revision] = object_id
        if object_id not in objects and size <= remaining:
            objects[object_id] = size
            remaining -= size
    values = frozen_blobs(list(objects), git) if objects else []
    if any(len(value) != recorded_size for value, recorded_size in zip(values, objects.values(), strict=True)):
        raise ValueError("Git blob sizes changed after preflight")
    return by_revision, dict(zip(objects, values, strict=True))


def audit_blob_reader(revisions, git, fallback):
    checked, cached = {}, {}
    pending = bool(revisions)

    def read(requested):
        nonlocal pending, checked, cached
        if pending:
            pending = False
            try:
                checked, cached = checked_blobs(revisions, git)
            except (OSError, ValueError, SubprocessError):
                pass
        if any(revision in checked and checked[revision] is None for revision in requested):
            raise ValueError("frozen evidence input is unavailable or exceeds its size limit")
        missing = [revision for revision in requested if checked.get(revision) not in cached]
        fetched = iter(fallback(missing)) if missing else iter(())
        return [cached[checked[revision]] if checked.get(revision) in cached else next(fetched)
                for revision in requested]

    return read
