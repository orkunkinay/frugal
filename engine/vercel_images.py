"""Summarize explicit native image settings without retaining source patterns."""

from math import prod

MAX_CHOICES = 64
MAX_DECLARATIONS = 64
AXES = (("sizes", "widths", 1, 2**31 - 1), ("qualities", "qualities", 1, 100))
PATTERNS = (("localPatterns", "local_pattern_count"), ("remotePatterns", "remote_pattern_count"))


def declared_images(config):
    settings = config["images"]
    if not isinstance(settings, dict):
        return dict(unresolved=["images"])
    result = {}
    unresolved = []
    for key, label, lower, upper in AXES:
        if key != "sizes" and key not in settings:
            continue
        values = settings.get(key)
        if (isinstance(values, list) and 1 <= len(values) <= MAX_CHOICES
                and all(type(value) is int and lower <= value <= upper for value in values)):
            result[label] = sorted(set(values))
        else:
            unresolved.append(key)
    if "formats" in settings:
        formats = settings["formats"]
        if (isinstance(formats, list) and 1 <= len(formats) <= MAX_CHOICES
                and all(value in ("image/avif", "image/webp") for value in formats)):
            result["formats"] = sorted(set(formats))
        else:
            unresolved.append("formats")
    if "minimumCacheTTL" in settings:
        lifetime = settings["minimumCacheTTL"]
        if type(lifetime) is int and 0 <= lifetime < 2**31:
            result["minimum_cache_ttl_seconds"] = lifetime
        else:
            unresolved.append("minimumCacheTTL")
    for key, label in PATTERNS:
        if key in settings:
            values = settings[key]
            if isinstance(values, list) and len(values) <= MAX_CHOICES and all(isinstance(value, dict) for value in values):
                result[label] = len(values)
            else:
                unresolved.append(key)
    axes = ("widths", "qualities", "formats")
    if all(axis in result for axis in axes):
        result["declared_combinations"] = prod(len(result[axis]) for axis in axes)
    return dict(result, unresolved=sorted(unresolved))
