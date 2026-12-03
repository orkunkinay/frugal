"""Find an exact experiment or lesson in bounded local first-parent history."""

from .data import MAX_INPUT, commit_hash, decode_json, versioned
from .git_evidence import frozen_blobs

HISTORY_BYTES = 4 * 1024 * 1024


def historical_blobs(path, limit, git):
    if not path.isascii() or any(char in path for char in "\r\n\0"):
        raise ValueError("history lookup requires a regular repository path")
    revisions = [commit_hash(line) for line in git(
        "log", "--first-parent", "--full-history", f"--max-count={limit + 1}",
        "--format=%H", "--no-decorate", "--no-notes", "--no-show-signature", "--", f":(literal){path}",
    ).decode("ascii").splitlines()]
    reason = "revision-limit" if len(revisions) > limit else "not-seen-in-local-history"
    history = dict(path=path, scanned=0, loaded_bytes=0)
    if not revisions:
        return [], history, reason
    examined = revisions[:limit]
    query = "".join(f"{commit}:{path}\n" for commit in examined).encode("ascii")
    metadata = git("cat-file", "--batch-check=%(objectname) %(objecttype) %(objectsize)",
                   input=query).decode("ascii").splitlines()
    remaining = HISTORY_BYTES
    selected = {}
    ordered = []
    for commit, line in zip(examined, metadata, strict=True):
        fields = line.split()
        if len(fields) != 3 or fields[1] != "blob":
            ordered.append((commit, None))
            continue
        blob, size = commit_hash(fields[0]), int(fields[2])
        if blob in selected:
            continue
        if not 0 <= size <= min(remaining, MAX_INPUT):
            reason = "byte-limit"
            break
        selected[blob] = commit
        ordered.append((commit, blob))
        remaining -= size
    contents = {}
    if selected:
        history["loaded_bytes"] = HISTORY_BYTES - remaining
        contents = dict(zip(selected, frozen_blobs(tuple(selected), git), strict=True))
    return [(commit, contents.get(blob)) for commit, blob in ordered], history, reason


def historical_entry(path, collection, key, statuses, limit, git):
    snapshots, history, reason = historical_blobs(path, limit, git)
    incomplete = False
    for commit, content in snapshots:
        if content is None:
            incomplete = True
            continue
        history["scanned"] += 1
        try:
            entries = versioned(decode_json(content))[collection]
        except (KeyError, TypeError, ValueError, RecursionError):
            incomplete = True
            continue
        if not isinstance(entries, dict):
            incomplete = True
            continue
        item = entries.get(key)
        if isinstance(item, dict) and item.get("status") in statuses:
            return item, dict(history, commit=commit)
    if incomplete and reason == "not-seen-in-local-history":
        reason = "incomplete-local-history"
    return None, dict(history, reason=reason)
