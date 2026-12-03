"""Inspect Wrangler declarations without running the provider CLI."""

from decimal import Decimal
import json
import re

from .data import number


JSON_STRING = r'"(?:\\.|[^"\\])*"'
COMMENTS = re.compile(f"({JSON_STRING})|//[^\n\r]*|/\\*[\\s\\S]*?\\*/")
TRAILING_COMMAS = re.compile(rf"({JSON_STRING})|,(?=\s*[\]}}])")
TELEMETRY_ORDER = ("enabled", "invocation_logs", "head_sampling_rate", "persist", "destinations")
QUEUE_LIMITS = {"max_batch_size": (1, 100), "max_batch_timeout": (0, 60), "max_retries": (0, 100)}
WRANGLER_MARKERS = (
    "r2_buckets", "observability", "queues", "kv_namespaces", "d1_databases", "durable_objects", "durable-object", "\\",
)
EXPORT_FIELDS = {
    "created": {"storage"}, "expecting-transfer": {"storage", "transfer_from"},
    "deleted": set(), "renamed": {"renamed_to"}, "transferred": {"transferred_to"},
}
LIFECYCLE_FIELDS = set().union(*EXPORT_FIELDS.values())


def wrangler_sections(filename, source):
    if not any(marker in source for marker in WRANGLER_MARKERS):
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


def present_name(value):
    return isinstance(value, str) and bool(value.strip())


def consumer_limits(config):
    result, unresolved = {}, []
    for key, (minimum, maximum) in QUEUE_LIMITS.items():
        if key not in config:
            continue
        value = config[key]
        if isinstance(value, Decimal) and value.is_finite() and minimum <= value <= maximum and value == int(value):
            value = int(value)
        if type(value) is int and minimum <= value <= maximum:
            result[key] = value
        else:
            unresolved.append(key)
    if "dead_letter_queue" in config:
        if present_name(config["dead_letter_queue"]):
            result["dead_letter_configured"] = True
        else:
            unresolved.append("dead_letter_queue")
    if unresolved:
        result["unresolved_fields"] = unresolved
    return result


def queue_declaration(raw):
    if not isinstance(raw, dict):
        return {}
    producers, consumers = (raw.get(key) for key in ("producers", "consumers"))
    producer_count = sum(isinstance(item, dict) and present_name(item.get("queue"))
                         and present_name(item.get("binding"))
                         for item in producers) if isinstance(producers, list) else 0
    consumers = ([item for item in consumers if isinstance(item, dict) and present_name(item.get("queue"))]
                 if isinstance(consumers, list) else [])
    if not (producer_count or consumers):
        return {}
    limits = [consumer_limits(item) for item in consumers[:8]]
    result = dict(producer_declarations=producer_count, consumer_declarations=len(consumers), consumer_limits=limits)
    if len(consumers) > len(limits):
        result["consumer_limits_omitted"] = len(consumers) - len(limits)
    return result


def d1_declaration(raw):
    if not isinstance(raw, list):
        return {}
    present = omitted = unresolved = 0
    for item in raw:
        if not isinstance(item, dict) or not present_name(item.get("binding")):
            continue
        if "database_id" not in item:
            omitted += 1
        elif present_name(item["database_id"]):
            present += 1
        else:
            unresolved += 1
    total = present + omitted + unresolved
    return (dict(binding_declarations=total, database_id_present=present, database_id_omitted=omitted,
                 database_id_unresolved=unresolved) if total else {})


def kv_declaration(raw):
    if not isinstance(raw, list):
        return {}
    identifiers = {field: dict(present=0, omitted=0, unresolved=0) for field in ("id", "preview_id")}
    remote = dict(enabled=0, disabled=0, omitted=0, unresolved=0)
    count = 0
    for item in raw:
        if not isinstance(item, dict) or not present_name(item.get("binding")):
            continue
        count += 1
        for field, counts in identifiers.items():
            if field not in item:
                counts["omitted"] += 1
            elif present_name(item[field]):
                counts["present"] += 1
            else:
                counts["unresolved"] += 1
        if "remote" not in item:
            remote["omitted"] += 1
        elif item["remote"] is True:
            remote["enabled"] += 1
        elif item["remote"] is False:
            remote["disabled"] += 1
        else:
            remote["unresolved"] += 1
    return dict(binding_declarations=count, **identifiers, remote=remote) if count else {}


def durable_object_declaration(raw):
    bindings = raw.get("bindings") if isinstance(raw, dict) else None
    if not isinstance(bindings, list):
        return {}
    same_worker = cross_worker = unresolved = 0
    for item in bindings:
        if not isinstance(item, dict) or not present_name(item.get("name")) or not present_name(item.get("class_name")):
            continue
        if "script_name" not in item and "environment" not in item:
            same_worker += 1
        elif present_name(item.get("script_name")) and ("environment" not in item or present_name(item["environment"])):
            cross_worker += 1
        else:
            unresolved += 1
    total = same_worker + cross_worker + unresolved
    if not total:
        return {}
    return dict(binding_declarations=total, same_worker_declarations=same_worker,
                cross_worker_declarations=cross_worker, unresolved_target_declarations=unresolved)


def durable_export_state(config):
    state = config.get("state", "created")
    required = EXPORT_FIELDS.get(state) if isinstance(state, str) else None
    if required is None or config.keys() & LIFECYCLE_FIELDS != required:
        return None
    if any(not present_name(config[field]) for field in required - {"storage"}):
        return None
    storage = config.get("storage")
    if "storage" in required and storage not in ("sqlite", "legacy-kv"):
        return None
    if "container" in config and (storage != "sqlite" or not present_name(config["container"])):
        return None
    return state


def durable_object_exports(section):
    raw = section.get("exports")
    if not isinstance(raw, dict):
        return {}
    exports = {name: config for name, config in raw.items()
               if isinstance(config, dict) and config.get("type") == "durable-object"}
    if not exports:
        return {}
    states = {name: durable_export_state(config) if present_name(name) else None for name, config in exports.items()}
    counts = dict.fromkeys(("live_sqlite", "live_legacy_kv", "receiving", "deleted", "renamed", "transferred", "unresolved"), 0)
    for name, state in states.items():
        config = exports[name]
        if state == "created":
            counts["live_sqlite" if config["storage"] == "sqlite" else "live_legacy_kv"] += 1
        elif state == "expecting-transfer":
            counts["receiving"] += 1
        elif state is None or (state == "renamed" and states.get(config["renamed_to"]) != "created"):
            counts["unresolved"] += 1
        else:
            counts[state] += 1
    migrations = section.get("migrations")
    return dict(counts, mixed_migrations=isinstance(migrations, list) and bool(migrations))


def wrangler_declarations(filename, source, limits):
    has_r2 = False
    counts, rows = dict.fromkeys(limits, 0), {name: [] for name in limits}
    for scope, section in wrangler_sections(filename, source):
        has_r2 = has_r2 or r2_binding(section)
        for name, detail in (("observability", telemetry_declaration(section.get("observability"))),
                             ("queues", queue_declaration(section.get("queues"))),
                             ("kv", kv_declaration(section.get("kv_namespaces"))),
                             ("d1", d1_declaration(section.get("d1_databases"))),
                             ("durable_objects", durable_object_declaration(section.get("durable_objects"))),
                             ("durable_exports", durable_object_exports(section))):
            if detail:
                counts[name] += 1
                if len(rows[name]) < limits[name]:
                    rows[name].append(dict(scope=scope, **detail))
    return has_r2, counts, rows
