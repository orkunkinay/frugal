"""Local, bounded estimates for an initially empty LRU cache."""

from collections import OrderedDict

from .data import versioned

MAX_REQUESTS = 20_000
MAX_CAPACITIES = 16
MAX_KEY = 2**31 - 1
MAX_RESPONSE_BYTES = 10**12


def replay_cache(document):
    """Return aggregate origin work for one ordered trace and several capacities."""
    versioned(document)
    if set(document) != {"version", "strategy", "capacities", "requests"} or document["strategy"] != "lru":
        raise ValueError("cache replay requires a versioned LRU trace and capacities")
    capacities = document["capacities"]
    if (not isinstance(capacities, list) or not 1 <= len(capacities) <= MAX_CAPACITIES
            or any(type(value) is not int or not 0 <= value <= MAX_REQUESTS for value in capacities)
            or any(left >= right for left, right in zip(capacities, capacities[1:]))):
        raise ValueError("select 1–16 strictly increasing cache capacities from 0 to 20000 objects")
    trace = document["requests"]
    if not isinstance(trace, list) or not 1 <= len(trace) <= MAX_REQUESTS:
        raise ValueError("cache replay requires 1–20000 ordered requests")
    keys = set()
    for row in trace:
        if not isinstance(row, list) or len(row) != 2:
            raise ValueError("each cache request requires an opaque integer ID and origin bytes or null")
        key, size = row
        if type(key) is not int or not 0 <= key <= MAX_KEY:
            raise ValueError("cache keys must be opaque nonnegative 32-bit integers")
        if size is not None and (type(size) is not int or not 0 <= size <= MAX_RESPONSE_BYTES):
            raise ValueError("origin bytes must be a nonnegative integer within range or null")
        keys.add(key)
    return dict(version=1, kind="projected", strategy="lru", requests=len(trace), distinct_keys=len(keys),
                capacities=[replay_capacity(trace, capacity) for capacity in capacities])


def replay_capacity(trace, capacity):
    recent = OrderedDict()
    requests = known = unknown = 0
    for key, size in trace:
        if key in recent:
            recent.move_to_end(key)
            continue
        requests += 1
        if size is None:
            unknown += 1
        else:
            known += size
        if capacity:
            if len(recent) == capacity:
                recent.popitem(last=False)
            recent[key] = None
    return dict(capacity=capacity, origin_requests=requests, origin_bytes=None if unknown else known,
                known_origin_bytes=known, unknown_origin_responses=unknown)
