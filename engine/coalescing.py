"""Compare joining in-flight origin work with starting each request separately."""

from heapq import heappop, heappush

from .cache_replay import MAX_KEY, MAX_REQUESTS, MAX_RESPONSE_BYTES
from .data import versioned

MAX_MILLISECONDS = 10**12


def validate_trace(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_REQUESTS:
        raise ValueError("coalescing replay requires 1–20000 ordered requests")
    previous = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != 4:
            raise ValueError("each request needs an opaque ID, origin bytes, arrival and origin duration")
        key, size, arrival, duration = row
        if type(key) is not int or not 0 <= key <= MAX_KEY:
            raise ValueError("work keys must be opaque nonnegative 32-bit integers")
        if size is not None and (type(size) is not int or not 0 <= size <= MAX_RESPONSE_BYTES):
            raise ValueError("origin bytes must be a nonnegative integer within range or null")
        if type(arrival) is not int or not previous <= arrival <= MAX_MILLISECONDS:
            raise ValueError("arrival times must be nondecreasing elapsed milliseconds")
        if type(duration) is not int or not 0 <= duration <= MAX_MILLISECONDS:
            raise ValueError("origin duration must be a whole number of milliseconds within range")
        previous = arrival


def scheduled_work(rows, *, coalesce):
    completing, in_flight = [], {}
    durations = []
    starts = known = unknown = peak = 0
    for key, size, arrival, duration in rows:
        while completing and completing[0][0] <= arrival:
            _, finished = heappop(completing)
            if coalesce:
                del in_flight[finished]
        if coalesce and key in in_flight:
            durations.append(in_flight[key] - arrival)
            continue
        starts += 1
        if size is None:
            unknown += 1
        else:
            known += size
        durations.append(duration)
        if duration:
            finish = arrival + duration
            heappush(completing, (finish, key))
            peak = max(peak, len(completing))
            if coalesce:
                in_flight[key] = finish
    ordered = sorted(durations)
    p95 = ordered[(len(ordered) * 95 + 99) // 100 - 1]
    return dict(origin_requests=starts, origin_bytes=None if unknown else known, known_origin_bytes=known,
                unknown_origin_responses=unknown, peak_origin_in_flight=peak,
                p95_latency_ms=p95, max_latency_ms=ordered[-1]), durations


def replay_coalescing(document):
    """Replay origin work at identical arrivals with and without overlap sharing."""
    versioned(document)
    if set(document) != {"version", "requests"}:
        raise ValueError("coalescing replay requires a versioned request trace")
    requests = document["requests"]
    validate_trace(requests)
    standalone, before = scheduled_work(requests, coalesce=False)
    coalesced, after = scheduled_work(requests, coalesce=True)
    baseline_bytes, candidate_bytes = standalone["origin_bytes"], coalesced["origin_bytes"]
    slower = extra = 0
    for left, right in zip(before, after, strict=True):
        delay = right - left
        slower += delay > 0
        extra = max(extra, delay)
    return dict(version=1, kind="projected", requests=len(requests), standalone=standalone, coalesced=coalesced,
                avoided_origin_requests=standalone["origin_requests"] - coalesced["origin_requests"],
                avoided_origin_bytes=None if None in (baseline_bytes, candidate_bytes) else baseline_bytes - candidate_bytes,
                slower_requests=slower, max_extra_latency_ms=extra)
