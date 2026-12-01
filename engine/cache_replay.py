"""Local, bounded estimates for an initially empty LRU cache."""

from collections import OrderedDict

from .data import versioned

MAX_REQUESTS = 20_000
MAX_CAPACITIES = 16
MAX_KEY = 2**31 - 1
MAX_RESPONSE_BYTES = 10**12
MAX_SECONDS = 10**12


def replay_cache(document):
    """Return aggregate origin work for one ordered trace and several capacities."""
    versioned(document)
    required = {"version", "strategy", "capacities", "requests"}
    if not required <= document.keys() <= required | {"invalidations", "ttl_seconds"} or document["strategy"] != "lru":
        raise ValueError("cache replay requires a versioned LRU trace and capacities")
    ttl = document.get("ttl_seconds")
    if "ttl_seconds" in document and (type(ttl) is not int or not 1 <= ttl <= MAX_SECONDS):
        raise ValueError("cache TTL must be a positive whole number of seconds within range")
    capacities = document["capacities"]
    if (not isinstance(capacities, list) or not 1 <= len(capacities) <= MAX_CAPACITIES
            or any(type(value) is not int or not 0 <= value <= MAX_REQUESTS for value in capacities)
            or any(left >= right for left, right in zip(capacities, capacities[1:]))):
        raise ValueError("select 1–16 strictly increasing cache capacities from 0 to 20000 objects")
    trace = document["requests"]
    if not isinstance(trace, list) or not 1 <= len(trace) <= MAX_REQUESTS:
        raise ValueError("cache replay requires 1–20000 ordered requests")
    keys = set()
    width = 2 if ttl is None else 3
    previous = 0
    for row in trace:
        if not isinstance(row, list) or len(row) != width:
            if ttl is not None:
                raise ValueError("timed cache requests require an opaque integer ID, origin bytes or null, and elapsed seconds")
            raise ValueError("each cache request requires an opaque integer ID and origin bytes or null")
        key, size = row[0], row[1]
        if type(key) is not int or not 0 <= key <= MAX_KEY:
            raise ValueError("cache keys must be opaque nonnegative 32-bit integers")
        if size is not None and (type(size) is not int or not 0 <= size <= MAX_RESPONSE_BYTES):
            raise ValueError("origin bytes must be a nonnegative integer within range or null")
        if ttl is not None:
            second = row[2]
            if type(second) is not int or not previous <= second <= MAX_SECONDS:
                raise ValueError("cache request times must be nondecreasing whole seconds within range")
            previous = second
        keys.add(key)
    invalidations = document.get("invalidations", [])
    events = invalidation_schedule(invalidations, len(trace))
    report = dict(version=1, kind="projected", strategy="lru", requests=len(trace), distinct_keys=len(keys))
    if ttl is None:
        batches = replay_batches(trace, events)
        report["capacities"] = [replay_capacity(batches, capacity, bool(events)) for capacity in capacities]
    else:
        report["ttl_seconds"] = ttl
        report["capacities"] = [replay_timed_capacity(trace, events, capacity, ttl) for capacity in capacities]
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
    result = cache_outcome(capacity, requests, known, unknown)
    if report_invalidations:
        result["discarded_cached_entries"] = discarded
    return result


def cache_outcome(capacity, requests, known, unknown):
    return dict(capacity=capacity, origin_requests=requests, origin_bytes=None if unknown else known,
                known_origin_bytes=known, unknown_origin_responses=unknown)


def replay_timed_capacity(trace, events, capacity, ttl):
    recent = OrderedDict()
    expires = OrderedDict()
    requests = known = unknown = expired = discarded = 0
    for index, (key, size, second) in enumerate(trace):
        # Writes arrive in time order. Hits update recency and leave expiry alone.
        while expires:
            first = next(iter(expires))
            if expires[first] > second:
                break
            del expires[first]
            del recent[first]
            expired += 1
        targets = events.get(index)
        if targets is not None:
            if None in targets:
                discarded += len(recent)
                recent.clear()
                expires.clear()
            else:
                for target in targets:
                    if target in recent:
                        discarded += 1
                        del recent[target]
                        del expires[target]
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
                oldest, _ = recent.popitem(last=False)
                del expires[oldest]
            recent[key] = None
            expires[key] = second + ttl
    result = cache_outcome(capacity, requests, known, unknown)
    result["expired_cached_entries"] = expired
    if events:
        result["discarded_cached_entries"] = discarded
    return result
