"""Normalize reviewed inference counters for a single billing rate class."""

from .data import identifier, number, utc_window, versioned


def token_count(value):
    if value is None:
        return None
    amount = number(value)
    if amount != amount.to_integral_value():
        raise ValueError("token counters must be whole numbers")
    return int(amount)


def reconcile_write_buckets(raw, total):
    if not isinstance(raw, dict) or not 1 <= len(raw) <= 8:
        raise ValueError("cache writes require 1–8 named rate buckets")
    buckets = {identifier(name): token_count(value) for name, value in raw.items()}
    minimum = sum(value for value in buckets.values() if value is not None)
    missing = sorted(name for name, value in buckets.items() if value is None)
    derived_total = total is None and not missing
    recovered = []
    if derived_total:
        total = minimum
    elif total is not None:
        remainder = total - minimum
        if remainder < 0 or (not missing and remainder):
            raise ValueError("cache write parts do not reconcile with their total")
        if len(missing) == 1 or not remainder:
            for name in missing:
                buckets[name] = remainder
            recovered = missing
    meters = {identifier(f"cache_write_{name}_tokens"): value for name, value in buckets.items()}
    return meters, total, minimum if total is None else total, recovered, derived_total


def normalize_token_usage(document):
    """Build non-overlapping text token meters without interpreting tariffs."""
    versioned(document)
    required = {"version", "scope", "source", "account", "input_accounting", "input_tokens",
                "cache_read_tokens", "cache_write_tokens", "output_tokens"}
    optional = {"cache_write_buckets", "reasoning_tokens", "workload", "window"}
    if not required <= document.keys() <= required | optional:
        raise ValueError("expected a reviewed token-usage envelope")
    mode = document["input_accounting"]
    if mode not in ("total", "uncached"):
        raise ValueError("input accounting must be total or uncached")
    account, scope, source = (identifier(document[key]) for key in ("account", "scope", "source"))
    reported, cached, writes, output = (token_count(document[key]) for key in
                                         ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens"))
    reasoning = token_count(document.get("reasoning_tokens"))
    if output is not None and reasoning is not None and reasoning > output:
        raise ValueError("reasoning tokens exceed the reported output total")
    recovered, derived_total = [], False
    if "cache_write_buckets" in document:
        write_meters, writes, write_minimum, recovered, derived_total = reconcile_write_buckets(
            document["cache_write_buckets"], writes)
    else:
        write_meters, write_minimum = {"cache_write_tokens": writes}, writes or 0

    known = None not in (reported, cached, writes)
    if mode == "total":
        if reported is not None and (cached or 0) + write_minimum > reported:
            raise ValueError("cache input exceeds the reported input total")
        total_input = reported
        uncached = reported - cached - writes if known else None
    else:
        uncached = reported
        total_input = reported + cached + writes if known else None
    values = dict(uncached_input_tokens=uncached, cache_read_tokens=cached, output_tokens=output, **write_meters)
    usage = {f"{account}/{key}": dict(unit="tokens", value=value) for key, value in values.items()}
    diagnostics = dict(total_input_tokens=total_input, cache_write_tokens=writes, reasoning_tokens=reasoning,
                       derived_cache_write_buckets=recovered, derived_cache_write_total=derived_total)
    workload = identifier(document["workload"]) if document.get("workload") is not None else None
    result = dict(version=1, kind="measured", coverage="partial", scope=scope, source=source,
                  workload=workload, usage=usage, diagnostics=diagnostics)
    if "window" in document:
        result["window"] = utc_window(document["window"])
    return result


def normalize_anthropic_messages(document):
    """Read a reviewed Messages usage object with separate cache lifetimes."""
    versioned(document)
    required = {"version", "scope", "source", "account", "usage"}
    if not required <= document.keys() <= required | {"workload", "window"}:
        raise ValueError("expected a reviewed Messages usage envelope")
    usage = document["usage"]
    counters = {"input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                "cache_creation"}
    if not isinstance(usage, dict) or not usage or not usage.keys() <= counters:
        raise ValueError("expected only supported Messages token counters")
    creation = usage.get("cache_creation")
    if creation is None:
        creation = {}
    lifetimes = {"ephemeral_5m": "ephemeral_5m_input_tokens", "ephemeral_1h": "ephemeral_1h_input_tokens"}
    if not isinstance(creation, dict) or not creation.keys() <= set(lifetimes.values()):
        raise ValueError("expected supported Messages cache lifetimes")
    reviewed = {key: value for key, value in document.items() if key != "usage"}
    reviewed.update(input_accounting="uncached", input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"), cache_read_tokens=usage.get("cache_read_input_tokens"),
                    cache_write_tokens=usage.get("cache_creation_input_tokens"),
                    cache_write_buckets={name: creation.get(field) for name, field in lifetimes.items()})
    return normalize_token_usage(reviewed)
