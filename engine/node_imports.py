"""Resolve a conservative local subset of Node package imports."""

from itertools import chain, islice
import re

LOCAL_PART = re.compile(r"[A-Za-z0-9_@.-]+")


def local_path(target):
    if not isinstance(target, str) or not target.startswith("./"):
        return None
    parts = target[2:].split("/")
    if any(part in {".", ".."} or part.lower() == "node_modules" or not LOCAL_PART.fullmatch(part) for part in parts):
        return None
    return target[2:]


def local_imports(raw, limit):
    exact, patterns = {}, []
    if not isinstance(raw, dict):
        return (exact, patterns), False
    limited = len(raw) > limit
    for alias, target in islice(raw.items(), limit):
        if not alias.startswith("#"):
            continue
        if "*" not in alias:
            exact[alias] = local_path(target)
        elif not limited and alias.count("*") == 1:
            prefix, _, suffix = alias.partition("*")
            patterns.append((prefix, suffix, target if isinstance(target, str) else None))
    patterns.sort(key=lambda rule: (-len(rule[0]), -len(rule[1])))
    return (exact, patterns), limited


def imported_path(mapping, specifier):
    if mapping is None or specifier.endswith("/"):
        return None
    exact, patterns = mapping
    if specifier in exact:
        return exact[specifier]
    for prefix, suffix, target in patterns:
        end = len(specifier) - len(suffix)
        if end > len(prefix) and specifier.startswith(prefix) and specifier.endswith(suffix):
            return None if target is None else local_path(target.replace("*", specifier[len(prefix):end]))
    return None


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
