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


def bound_partial_input(values, write_meters, *, total, cached, writes, write_minimum):
    upper = {}
    if total is not None:
        remainder = total - (cached or 0) - write_minimum
        upper.update(uncached_input_tokens=remainder, cache_read_tokens=remainder)
        if writes is None:
            upper.update(dict.fromkeys(write_meters, remainder))
    if writes is not None:
        write_remainder = writes - sum(value for value in write_meters.values() if value is not None)
        upper.update(dict.fromkeys(write_meters, write_remainder))

    bounds, zeros = {}, []
    for meter, maximum in upper.items():
        if values[meter] is None:
            if maximum:
                bounds[meter] = dict(low=0, high=maximum)
            else:
                values[meter] = 0
                zeros.append(meter)
    return bounds, sorted(zeros)


def token_partitions(account, values, write_meters, total, writes):
    partitions = []
    ordinary = ("uncached_input_tokens", "cache_read_tokens")

    def add(amount, meters):
        unresolved = sorted(meter for meter in meters if values[meter] is None)
        if len(unresolved) > 1:
            remaining = amount - sum(values[meter] for meter in meters if values[meter] is not None)
            partitions.append(dict(total=remaining, meters=[f"{account}/{meter}" for meter in unresolved]))

    if writes is not None:
        add(writes, write_meters)
        if total is not None:
            add(total - writes, ordinary)
    elif total is not None:
        add(total, (*ordinary, *write_meters))
    return partitions


def normalize_token_usage(document, *, include_bounds=False, include_partitions=False):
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
    bounds, zeros = {}, []
    if include_bounds or include_partitions:
        bounds, zeros = bound_partial_input(values, write_meters, total=total_input, cached=cached,
                                          writes=writes, write_minimum=write_minimum)
        if writes is None and all(values[key] is not None for key in write_meters):
            writes = sum(values[key] for key in write_meters)
            derived_total = True
    usage = {f"{account}/{key}": dict(unit="tokens", value=value) for key, value in values.items()}
    diagnostics = dict(total_input_tokens=total_input, cache_write_tokens=writes, reasoning_tokens=reasoning,
                       derived_cache_write_buckets=recovered, derived_cache_write_total=derived_total)
    workload = identifier(document["workload"]) if document.get("workload") is not None else None
    result = dict(version=1, kind="measured", coverage="partial", scope=scope, source=source,
                  workload=workload, usage=usage, diagnostics=diagnostics)
    if bounds:
        result["usage_bounds"] = {f"{account}/{key}": limits for key, limits in bounds.items()}
    if include_partitions:
        partitions = token_partitions(account, values, write_meters, total_input, writes)
        if partitions:
            result["usage_partitions"] = partitions
    if zeros:
        diagnostics["zero_from_input_totals"] = zeros
    if "window" in document:
        result["window"] = utc_window(document["window"])
    return result


def reviewed_provider_usage(document, fields):
    versioned(document)
    required = {"version", "scope", "source", "account", "usage"}
    if not required <= document.keys() <= required | {"workload", "window"}:
        raise ValueError("expected a reviewed provider token usage envelope")
    usage = document["usage"]
    if not isinstance(usage, dict) or not usage or not usage.keys() <= fields:
        raise ValueError("expected only supported provider token counters")
    return {key: value for key, value in document.items() if key != "usage"}, usage


def usage_details(value, allowed, label):
    if value is None:
        return {}
    if not isinstance(value, dict) or not value.keys() <= allowed:
        raise ValueError(f"expected supported {label}")
    return value


def normalize_anthropic_messages(document, *, include_bounds=False, include_partitions=False):
    """Read a reviewed Messages usage object with separate cache lifetimes."""
    reviewed, usage = reviewed_provider_usage(
        document, {"input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                   "cache_creation"})
    lifetimes = {"ephemeral_5m": "ephemeral_5m_input_tokens", "ephemeral_1h": "ephemeral_1h_input_tokens"}
    creation = usage_details(usage.get("cache_creation"), set(lifetimes.values()), "Messages cache lifetimes")
    reviewed.update(input_accounting="uncached", input_tokens=usage.get("input_tokens"),
                    output_tokens=usage.get("output_tokens"), cache_read_tokens=usage.get("cache_read_input_tokens"),
                    cache_write_tokens=usage.get("cache_creation_input_tokens"),
                    cache_write_buckets={name: creation.get(field) for name, field in lifetimes.items()})
    return normalize_token_usage(reviewed, include_bounds=include_bounds, include_partitions=include_partitions)


def normalize_openai_responses(document, *, include_bounds=False, include_partitions=False):
    """Read reviewed inclusive Responses usage and disjoint billed token classes."""
    reviewed, usage = reviewed_provider_usage(
        document, {"input_tokens", "output_tokens", "input_tokens_details", "output_tokens_details", "total_tokens"})
    inputs = usage_details(usage.get("input_tokens_details"),
                           {"cached_tokens", "cache_write_tokens", "cache_write_tokens_details"}, "Responses input details")
    outputs = usage_details(usage.get("output_tokens_details"), {"reasoning_tokens"}, "Responses output details")
    lifetimes = {"ttl_30m": "ttl_30m_tokens", "ttl_12h": "ttl_12h_tokens"}
    creation = usage_details(inputs.get("cache_write_tokens_details"), set(lifetimes.values()), "Responses cache lifetimes")
    input_count, output_count, aggregate = (token_count(usage.get(field)) for field in
                                            ("input_tokens", "output_tokens", "total_tokens"))
    known = (input_count or 0) + (output_count or 0)
    if aggregate is not None and (known > aggregate or (None not in (input_count, output_count) and known != aggregate)):
        raise ValueError("response token totals do not reconcile")
    derived = None
    if (include_bounds or include_partitions) and aggregate is not None:
        if input_count is None and output_count is not None:
            input_count = aggregate - output_count
            derived = "input_tokens"
        elif input_count is not None and output_count is None:
            output_count = aggregate - input_count
            derived = "output_tokens"
        elif output_count is None and (token_count(outputs.get("reasoning_tokens")) or 0) > aggregate:
            raise ValueError("reasoning tokens exceed the combined response total")
    reviewed.update(input_accounting="total", input_tokens=input_count, output_tokens=output_count,
                    cache_read_tokens=inputs.get("cached_tokens"), cache_write_tokens=inputs.get("cache_write_tokens"),
                    reasoning_tokens=outputs.get("reasoning_tokens"),
                    cache_write_buckets={name: creation.get(field) for name, field in lifetimes.items()})
    result = normalize_token_usage(reviewed, include_bounds=include_bounds, include_partitions=include_partitions)
    if derived is not None:
        result["diagnostics"]["derived_response_token_subtotal"] = derived
    return result
