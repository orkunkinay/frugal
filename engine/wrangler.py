"""Inspect Wrangler declarations without running the provider CLI."""

from decimal import Decimal
import json
import re

from .data import number


JSON_STRING = r'"(?:\\.|[^"\\])*"'
COMMENTS = re.compile(f"({JSON_STRING})|//[^\n\r]*|/\\*[\\s\\S]*?\\*/")
TRAILING_COMMAS = re.compile(rf"({JSON_STRING})|,(?=\s*[\]}}])")
TELEMETRY_ORDER = ("enabled", "invocation_logs", "head_sampling_rate", "persist", "destinations")


def wrangler_sections(filename, source):
    if not any(marker in source for marker in ("r2_buckets", "observability", "\\")):
        return
    try:
        if filename == "wrangler.toml":
            import tomllib

            config = tomllib.loads(source, parse_float=Decimal)
        else:
            if filename == "wrangler.jsonc":
                source = COMMENTS.sub(lambda match: match[1] if match[1] is not None else " ", source)
                source = TRAILING_COMMAS.sub(lambda match: match[1] or "", source)
            config = json.loads(source, parse_float=Decimal)
    except (ValueError, RecursionError):
        return
    if not isinstance(config, dict):
        return
    environments = config.get("env")
    yield "root", config
    if isinstance(environments, dict):
        for section in environments.values():
            if isinstance(section, dict):
                yield "environment", section


def r2_binding(section):
    bindings = section.get("r2_buckets")
    return isinstance(bindings, list) and any(isinstance(item, dict) and isinstance(item.get("binding"), str)
                                               and item["binding"].strip() for item in bindings)


def declares_r2_binding(filename, source):
    return any(r2_binding(section) for _, section in wrangler_sections(filename, source))


def sampling_rate(value):
    if not isinstance(value, Decimal) and type(value) is not int:
        return None
    try:
        rate = number(value)
    except ValueError:
        return None
    return rate if rate <= 1 else None


def telemetry_fields(raw, flags, *, destinations=False):
    result = {}
    unresolved = []
    for key in flags:
        if key not in raw:
            continue
        if type(raw[key]) is bool:
            result[key] = raw[key]
        else:
            unresolved.append(key)
    if "head_sampling_rate" in raw:
        rate = sampling_rate(raw["head_sampling_rate"])
        if rate is None:
            unresolved.append("head_sampling_rate")
        else:
            result["head_sampling_rate"] = rate
    if destinations and "destinations" in raw:
        choices = raw["destinations"]
        if isinstance(choices, list) and all(isinstance(choice, str) and choice.strip() for choice in choices):
            result["export_configured"] = bool(choices)
        else:
            unresolved.append("destinations")
    if unresolved:
        result["unresolved_fields"] = [key for key in TELEMETRY_ORDER if key in unresolved]
    return result


def telemetry_declaration(raw):
    if not isinstance(raw, dict):
        return {}
    result = telemetry_fields(raw, ("enabled",))
    for kind, flags in (("logs", ("enabled", "invocation_logs", "persist")), ("traces", ("enabled", "persist"))):
        settings = raw.get(kind)
        if isinstance(settings, dict):
            detail = telemetry_fields(settings, flags, destinations=True)
            if detail:
                result[kind] = detail
        elif kind in raw:
            result.setdefault("unresolved_fields", []).append(kind)
    return result


def wrangler_declarations(filename, source, limit):
    has_r2 = False
    rows = []
    count = 0
    for scope, section in wrangler_sections(filename, source):
        has_r2 = has_r2 or r2_binding(section)
        detail = telemetry_declaration(section.get("observability"))
        if detail:
            count += 1
            if len(rows) < limit:
                rows.append(dict(scope=scope, **detail))
    return has_r2, count, rows
