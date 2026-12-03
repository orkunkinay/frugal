"""Resolve a conservative local subset of Node package imports."""

from itertools import chain, islice
import re

LOCAL_PART = re.compile(r"[A-Za-z0-9_@.-]+")
PACKAGE_SPECIFIER = re.compile(r"(?:@[A-Za-z0-9_.-]+/)?[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


def permitted_segment(part):
    return part not in {".", ".."} and part.lower() != "node_modules"


def local_path(target):
    if not isinstance(target, str) or not target.startswith("./"):
        return None
    parts = target[2:].split("/")
    if any(not permitted_segment(part) or not LOCAL_PART.fullmatch(part) for part in parts):
        return None
    return target[2:]


def invariant_target(declaration):
    if isinstance(declaration, str):
        return declaration
    if not isinstance(declaration, dict):
        return None
    fallback = declaration.get("default")
    if not isinstance(fallback, str) or any(key.isdecimal() for key in declaration):
        return None
    for condition, target in declaration.items():
        if condition == "default":
            return fallback
        if target != fallback:
            return None
    return None


def local_imports(raw, limit):
    exact, patterns = {}, []
    if not isinstance(raw, dict):
        return (exact, patterns), False
    limited = len(raw) > limit
    for alias, target in islice(raw.items(), limit):
        if not alias.startswith("#"):
            continue
        if "*" not in alias:
            exact[alias] = invariant_target(target)
        elif not limited and alias.count("*") == 1:
            prefix, _, suffix = alias.partition("*")
            patterns.append((prefix, suffix, invariant_target(target)))
    patterns.sort(key=lambda rule: (-len(rule[0]), -len(rule[1])))
    return (exact, patterns), limited


def describe_target(target):
    if target is None:
        return None
    if target.startswith("./"):
        path = local_path(target)
        return ("file", path) if path is not None else None
    if PACKAGE_SPECIFIER.fullmatch(target) and all(permitted_segment(part) for part in target.split("/")):
        return "package", target
    return None


def imported_target(mapping, specifier):
    if mapping is None or specifier.endswith("/"):
        return None
    exact, patterns = mapping
    if specifier in exact:
        return describe_target(exact[specifier])
    for prefix, suffix, target in patterns:
        end = len(specifier) - len(suffix)
        if end > len(prefix) and specifier.startswith(prefix) and specifier.endswith(suffix):
            return None if target is None else describe_target(target.replace("*", specifier[len(prefix):end]))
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
