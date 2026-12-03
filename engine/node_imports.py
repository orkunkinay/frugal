"""Resolve a conservative local subset of Node package imports."""

from itertools import chain, islice
import re

LOCAL_PART = re.compile(r"[A-Za-z0-9_@.-]+")


def exact_local_imports(raw, limit):
    entries = {}
    if not isinstance(raw, dict):
        return entries, False
    for alias, target in islice(raw.items(), limit):
        if not alias.startswith("#") or "*" in alias or not isinstance(target, str) or not target.startswith("./"):
            continue
        parts = target[2:].split("/")
        if all(part not in {".", ".."} and part.lower() != "node_modules" and LOCAL_PART.fullmatch(part)
               for part in parts):
            entries[alias] = target[2:]
    return entries, len(raw) > limit


def nearest_package(directory, root):
    for candidate in chain((directory,), directory.parents):
        manifest = candidate / "package.json"
        try:
            if manifest.is_symlink():
                return None
            if manifest.is_file():
                return candidate
        except OSError:
            return None
        if candidate == root:
            break
    return None
