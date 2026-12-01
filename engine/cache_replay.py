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
    required = {"version", "strategy", "capacities", "requests"}
    if not required <= document.keys() <= required | {"invalidations"} or document["strategy"] != "lru":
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
    invalidations = document.get("invalidations", [])
    events = invalidation_schedule(invalidations, len(trace))
    batches = replay_batches(trace, events)
    report = dict(version=1, kind="projected", strategy="lru", requests=len(trace), distinct_keys=len(keys),
                  capacities=[replay_capacity(batches, capacity, bool(events)) for capacity in capacities])
    if events:
        report["invalidations"] = len(invalidations)
    return report


def invalidation_schedule(invalidations, count):
    if not isinstance(invalidations, list) or len(invalidations) > MAX_REQUESTS:
        raise ValueError("cache replay accepts up to 20000 invalidation events")
    schedule = {}
    previous = 0
    for event in invalidations:
        if not isinstance(event, list) or len(event) != 2:
            raise ValueError("each invalidation needs a request index and an opaque ID or null")
        index, target = event
        if type(index) is not int or not previous <= index < count:
            raise ValueError("invalidation indices must be ordered and within the trace")
        if target is not None and (type(target) is not int or not 0 <= target <= MAX_KEY):
            raise ValueError("invalidation targets must be opaque integer IDs or null")
        targets = schedule.setdefault(index, set())
        if target in targets or None in targets or (target is None and targets):
            raise ValueError("an invalidation index cannot repeat or combine full and selective events")
        targets.add(target)
        previous = index
    return schedule


def replay_batches(trace, events):
    if not events:
        return [((), trace)]
    batches = []
    start, invalidated = 0, ()
    for end, targets in events.items():
        if end > start:
            batches.append((invalidated, trace[start:end]))
        start, invalidated = end, targets
    batches.append((invalidated, trace[start:]))
    return batches


def replay_capacity(batches, capacity, report_invalidations):
    recent = OrderedDict()
    requests = known = unknown = discarded = 0
    for invalidated, batch in batches:
        if None in invalidated:
            discarded += len(recent)
            recent.clear()
        else:
            for target in invalidated:
                if target in recent:
                    discarded += 1
                    del recent[target]
        for key, size in batch:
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
    result = dict(capacity=capacity, origin_requests=requests, origin_bytes=None if unknown else known,
                  known_origin_bytes=known, unknown_origin_responses=unknown)
    if report_invalidations:
        result["discarded_cached_entries"] = discarded
    return result
