"""Local, bounded estimates for an initially empty LRU cache."""

from collections import OrderedDict

from .data import versioned

MAX_REQUESTS = 20_000
MAX_CAPACITIES = 16
MAX_SCOPES = 64
MAX_KEY = 2**31 - 1
MAX_RESPONSE_BYTES = 10**12
MAX_CACHE_BYTES = 10**15
MAX_SECONDS = 10**12


def replay_cache(document):
    """Return aggregate origin work for one ordered trace and several capacities."""
    versioned(document)
    required = {"version", "strategy", "capacities", "requests"}
    optional = {"invalidations", "ttl_seconds", "ttl_basis", "capacity_unit", "max_object_bytes",
                "max_write_age_seconds", "residency_end_seconds", "scope_ids"}
    if not required <= document.keys() <= required | optional or document["strategy"] != "lru":
        raise ValueError("cache replay requires a versioned LRU trace and capacities")
    unit = document.get("capacity_unit", "objects")
    if unit not in ("objects", "bytes"):
        raise ValueError("cache capacities must use objects or bytes")
    weighted = unit == "bytes"
    max_object = document.get("max_object_bytes")
    if "max_object_bytes" in document:
        if not weighted:
            raise ValueError("object admission limit requires byte capacities")
        if type(max_object) is not int or not 0 <= max_object <= MAX_RESPONSE_BYTES:
            raise ValueError("object admission limit must be a whole number of bytes within range")
    ttl = document.get("ttl_seconds")
    if "ttl_seconds" in document and (type(ttl) is not int or not 1 <= ttl <= MAX_SECONDS):
        raise ValueError("cache TTL must be a positive whole number of seconds within range")
    residency_end = document.get("residency_end_seconds")
    if "residency_end_seconds" in document and (not weighted or ttl is None):
        raise ValueError("cache residency requires timed byte capacities")
    basis = document.get("ttl_basis", "write")
    if basis not in ("write", "access"):
        raise ValueError("cache expiry basis must be write or access")
    if "ttl_basis" in document and ttl is None:
        raise ValueError("cache expiry basis requires a TTL")
    idle = basis == "access"
    max_write_age = document.get("max_write_age_seconds")
    if "max_write_age_seconds" in document:
        if not idle:
            raise ValueError("maximum write age requires access-based expiry")
        if type(max_write_age) is not int or not 1 <= max_write_age <= MAX_SECONDS:
            raise ValueError("maximum write age must be a positive whole number of seconds within range")
    capacities = document["capacities"]
    maximum = MAX_CACHE_BYTES if weighted else MAX_REQUESTS
    if (not isinstance(capacities, list) or not 1 <= len(capacities) <= MAX_CAPACITIES
            or any(type(value) is not int or not 0 <= value <= maximum for value in capacities)
            or any(left >= right for left, right in zip(capacities, capacities[1:]))):
        if weighted:
            raise ValueError("select 1–16 strictly increasing byte capacities within range")
        raise ValueError("select 1–16 strictly increasing cache capacities from 0 to 20000 objects")
    trace = document["requests"]
    if not isinstance(trace, list) or not 1 <= len(trace) <= MAX_REQUESTS:
        raise ValueError("cache replay requires 1–20000 ordered requests")
    keys = set()
    width = 2 + (ttl is not None) + weighted
    footprint_rows = [] if weighted or idle else None
    previous = 0
    for row in trace:
        if not isinstance(row, list) or len(row) != width:
            if weighted:
                raise ValueError("byte-capacity requests need a known stored footprint")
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
        if weighted:
            footprint = row[-1]
            if type(footprint) is not int or not 1 <= footprint <= MAX_RESPONSE_BYTES:
                raise ValueError("stored footprint must be a positive integer within range")
        if footprint_rows is not None:
            footprint_rows.append((key, size, previous, footprint if weighted else 1))
        keys.add(key)
    if "residency_end_seconds" in document and (type(residency_end) is not int
                                                or not previous <= residency_end <= MAX_SECONDS):
        raise ValueError("cache residency horizon must end at or after the final request within range")
    invalidations = document.get("invalidations", [])
    events = invalidation_schedule(invalidations, len(trace))
    scopes = split_cache_scopes(trace, events, document["scope_ids"]) if "scope_ids" in document else None
    report = dict(version=1, kind="projected", strategy="lru", requests=len(trace), distinct_keys=len(keys))
    fit = None
    if len(capacities) > 1:
        fit = byte_fit_bound(footprint_rows, max_object, capacities[-2]) if weighted else len(keys)
    if footprint_rows is not None:
        if weighted:
            report["capacity_unit"] = unit
        report["capacities"] = replay_capacities(
            capacities, fit, lambda size: replay_weighted_capacity(
                footprint_rows, events, size, ttl, max_object, idle=idle, report_footprint=weighted,
                max_write_age=max_write_age, residency_end=residency_end))
        if max_object is not None:
            report["max_object_bytes"] = max_object
        if ttl is not None:
            report["ttl_seconds"] = ttl
    elif ttl is None:
        batches = replay_batches(trace, events)
        report["capacities"] = replay_capacities(capacities, fit,
                                                lambda size: replay_capacity(batches, size, bool(events)))
    else:
        report["ttl_seconds"] = ttl
        report["capacities"] = replay_capacities(capacities, fit,
                                                lambda size: replay_timed_capacity(trace, events, size, ttl))
    if events:
        report["invalidations"] = len(invalidations)
    if "ttl_basis" in document:
        report["ttl_basis"] = basis
    if max_write_age is not None:
        report["max_write_age_seconds"] = max_write_age
    if residency_end is not None:
        report["residency_end_seconds"] = residency_end
    if scopes is not None:
        report["scope_local"] = replay_cache_scopes(document, scopes, report["capacities"])
    return report


def split_cache_scopes(trace, events, ids):
    if not isinstance(ids, list) or len(ids) != len(trace):
        raise ValueError("provide one cache scope ID per request")
    scopes = {}
    for index, (request, scope) in enumerate(zip(trace, ids, strict=True)):
        if type(scope) is not int or not 0 <= scope <= MAX_KEY:
            raise ValueError("cache scope IDs must be opaque nonnegative 32-bit integers")
        requests, invalidations = scopes.setdefault(scope, ([], []))
        if len(scopes) > MAX_SCOPES:
            raise ValueError("cache replay accepts up to 64 cache scopes")
        invalidations.extend([len(requests), target] for target in events.get(index, ()))
        requests.append(request)
    return scopes


def replay_cache_scopes(document, scopes, shared):
    count = len(scopes)
    if count == 1:
        separate = [shared]
    else:
        options = {key: value for key, value in document.items() if key not in ("scope_ids", "requests", "invalidations")}
        separate = [replay_cache(dict(options, requests=trace, invalidations=events))["capacities"]
                    for trace, events in scopes.values()]
    additive = ("origin_requests", "known_origin_bytes", "unknown_origin_responses", "expired_cached_entries",
                "discarded_cached_entries", "oversize_origin_responses", "admission_bypasses", "expired_by_write_age")
    capacities = []
    for rows in zip(*separate, strict=True):
        capacity = rows[0]["capacity"]
        result = dict(capacity_per_scope=capacity, total_capacity=capacity * count)
        for field in additive:
            amounts = [row[field] for row in rows if field in row]
            if amounts:
                result[field] = sum(amounts)
        result["origin_bytes"] = None if result["unknown_origin_responses"] else result["known_origin_bytes"]
        if "peak_cached_bytes" in rows[0]:
            result["sum_of_scope_peaks_bytes"] = sum(row["peak_cached_bytes"] for row in rows)
        if "max_hit_age_seconds" in rows[0]:
            ages = (row["max_hit_age_seconds"] for row in rows if row["max_hit_age_seconds"] is not None)
            result["max_hit_age_seconds"] = max(ages, default=None)
        if "residency" in rows[0]:
            result["residency"] = {field: sum(row["residency"][field] for row in rows) for field in rows[0]["residency"]}
        capacities.append(result)
    return dict(scopes=count, capacities=capacities)


def byte_fit_bound(trace, max_object, penultimate):
    """Bound simultaneous occupancy and ensure physical bypass never changes."""
    maxima = {}
    total = largest = 0
    cutoff = MAX_RESPONSE_BYTES if max_object is None else max_object
    for key, _, _, footprint in trace:
        if footprint > penultimate:
            return None
        largest = max(largest, footprint)
        prior = maxima.get(key, 0)
        if footprint <= cutoff and footprint > prior:
            total += footprint - prior
            if total > penultimate:
                return None
            maxima[key] = footprint
    return max(total, largest)


def replay_capacities(capacities, fit, simulate):
    shared = None
    rows = []
    for capacity in capacities:
        if shared is not None:
            row = dict(shared, capacity=capacity)
            if "residency" in shared:
                row["residency"] = dict(shared["residency"])
        else:
            row = simulate(capacity)
            if fit is not None and capacity >= fit:
                shared = row
        rows.append(row)
    return rows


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


def replay_weighted_capacity(trace, events, capacity, ttl, max_object=None, *, idle=False, report_footprint=True,
                             max_write_age=None, residency_end=None):
    recent = OrderedDict()
    expires = OrderedDict()
    track_residency = residency_end is not None
    written = {} if idle or track_residency else None
    max_age = None
    requests = known = unknown = expired = discarded = oversized = occupied = peak = 0
    admission_bypasses = expired_by_age = 0
    cutoff = MAX_RESPONSE_BYTES if max_object is None else max_object
    eager_seconds = request_cleanup_seconds = 0

    def account_residency(key, removal_second):
        # Expiring earlier during a gap cannot change the next request's cache hit.
        nonlocal eager_seconds, request_cleanup_seconds
        start = written[key]
        stop = min(removal_second, expires[key])
        if max_write_age is not None:
            stop = min(stop, start + max_write_age)
        eager_seconds += recent[key] * (stop - start)
        request_cleanup_seconds += recent[key] * (removal_second - start)

    for index, (key, size, second, footprint) in enumerate(trace):
        # Hits reorder idle deadlines and keep the original write ordering.
        while max_write_age is not None and written:
            first = next(iter(written))
            deadline = written[first] + max_write_age
            if deadline > second:
                break
            if track_residency:
                account_residency(first, second)
            expired_by_age += deadline <= expires.pop(first)
            del written[first]
            occupied -= recent.pop(first)
            expired += 1
        while expires:
            first = next(iter(expires))
            if expires[first] > second:
                break
            if track_residency:
                account_residency(first, second)
            del expires[first]
            occupied -= recent.pop(first)
            if written is not None:
                del written[first]
            expired += 1
        targets = events.get(index)
        if targets is not None:
            if None in targets:
                discarded += len(recent)
                if track_residency:
                    for resident in recent:
                        account_residency(resident, second)
                recent.clear()
                expires.clear()
                if written is not None:
                    written.clear()
                occupied = 0
            else:
                for target in targets:
                    if target in recent:
                        discarded += 1
                        if track_residency:
                            account_residency(target, second)
                        occupied -= recent.pop(target)
                        expires.pop(target, None)
                        if written is not None:
                            del written[target]
        if key in recent:
            recent.move_to_end(key)
            if idle:
                max_age = max(max_age or 0, second - written[key])
                expires[key] = second + ttl
                expires.move_to_end(key)
            continue
        requests += 1
        if size is None:
            unknown += 1
        else:
            known += size
        if footprint > capacity:
            oversized += 1
            continue
        if footprint > cutoff:
            admission_bypasses += 1
            continue
        while occupied + footprint > capacity:
            if track_residency:
                account_residency(next(iter(recent)), second)
            oldest, resident_bytes = recent.popitem(last=False)
            occupied -= resident_bytes
            expires.pop(oldest, None)
            if written is not None:
                del written[oldest]
        recent[key] = footprint
        occupied += footprint
        peak = max(peak, occupied)
        if ttl is not None:
            expires[key] = second + ttl
        if written is not None:
            written[key] = second
    result = cache_outcome(capacity, requests, known, unknown)
    if report_footprint:
        result.update(peak_cached_bytes=peak, oversize_origin_responses=oversized)
    if idle:
        result["max_hit_age_seconds"] = max_age
    if max_object is not None:
        result["admission_bypasses"] = admission_bypasses
    if ttl is not None:
        result["expired_cached_entries"] = expired
    if max_write_age is not None:
        result["expired_by_write_age"] = expired_by_age
    if events:
        result["discarded_cached_entries"] = discarded
    if track_residency:
        for key in recent:
            account_residency(key, residency_end)
        result["residency"] = dict(eager_expiry_byte_seconds=eager_seconds,
                                   request_cleanup_byte_seconds=request_cleanup_seconds)
    return result
