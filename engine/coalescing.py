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


def peak_work(events):
    active = peak = 0
    for _, change in sorted(events):
        active += change
        peak = max(peak, active)
    return peak


def scheduled_work(rows, *, coalesce, wait_budget=None, join_delays=None):
    completing, in_flight = [], {}
    durations = []
    starts = known = unknown = peak = 0
    events = [] if wait_budget is not None else None
    fallbacks = 0
    for key, size, arrival, duration in rows:
        while completing and completing[0][0] <= arrival:
            _, finished = heappop(completing)
            if coalesce:
                del in_flight[finished]
        launch = arrival
        if coalesce and key in in_flight:
            shared = in_flight[key] - arrival
            if join_delays is not None:
                join_delays.append(shared)
            if wait_budget is None or shared <= wait_budget:
                durations.append(shared)
                continue
            launch += wait_budget
            fallbacks += 1
            durations.append(min(shared, wait_budget + duration))
        else:
            durations.append(duration)
            if duration:
                finish = arrival + duration
                heappush(completing, (finish, key))
                peak = max(peak, len(completing))
                if coalesce:
                    in_flight[key] = finish
        starts += 1
        if size is None:
            unknown += 1
        else:
            known += size
        if events is not None and duration:
            events.extend(((launch, 1), (launch + duration, -1)))
    ordered = sorted(durations)
    p95 = ordered[(len(ordered) * 95 + 99) // 100 - 1]
    result = dict(origin_requests=starts, origin_bytes=None if unknown else known, known_origin_bytes=known,
                  unknown_origin_responses=unknown, peak_origin_in_flight=peak,
                  p95_latency_ms=p95, max_latency_ms=ordered[-1])
    if events is not None:
        result.update(wait_budget_ms=wait_budget, fallback_requests=fallbacks, peak_origin_in_flight=peak_work(events))
    return result, durations


def impact(standalone, candidate, before, after):
    baseline_bytes, candidate_bytes = standalone["origin_bytes"], candidate["origin_bytes"]
    slower = extra = 0
    for left, right in zip(before, after, strict=True):
        delay = right - left
        slower += delay > 0
        extra = max(extra, delay)
    return dict(avoided_origin_requests=standalone["origin_requests"] - candidate["origin_requests"],
                avoided_origin_bytes=None if None in (baseline_bytes, candidate_bytes) else baseline_bytes - candidate_bytes,
                slower_requests=slower, max_extra_latency_ms=extra)


def bounded_work(requests, wait, standalone, before):
    result, after = scheduled_work(requests, coalesce=True, wait_budget=wait)
    return dict(result, **impact(standalone, result, before, after))


def sharing_results(requests, standalone, before, wait, limit):
    join_delays = [] if limit is not None else None
    coalesced, after = scheduled_work(requests, coalesce=True, join_delays=join_delays)
    savings = impact(standalone, coalesced, before, after)
    report = dict(coalesced=coalesced, **savings)
    if wait is not None:
        report["bounded_wait"] = bounded_work(requests, wait, standalone, before)
    if limit is not None:
        longest_join = max(join_delays, default=0)
        # Added latency is clipped by the wait. Origin work changes only when
        # that wait reaches an observed join delay, so stop at the cheapest plateau's start.
        ceiling = longest_join if savings["max_extra_latency_ms"] <= limit else limit
        selected = max((delay for delay in join_delays if delay <= ceiling), default=0)
        if not selected:
            option = dict(standalone, wait_budget_ms=None, fallback_requests=0, avoided_origin_requests=0,
                          avoided_origin_bytes=None if standalone["origin_bytes"] is None else 0,
                          slower_requests=0, max_extra_latency_ms=0)
        elif selected == longest_join:
            option = dict(coalesced, wait_budget_ms=selected, fallback_requests=0, **savings)
        elif selected == wait:
            option = report["bounded_wait"]
        else:
            option = bounded_work(requests, selected, standalone, before)
        report["latency_constrained"] = dict(option, allowed_extra_latency_ms=limit,
                                             strategy="bounded-wait" if selected else "standalone")
    return report


def worker_requests(requests, workers):
    identifiers = {}
    result = []
    for worker, (key, size, start, duration) in zip(workers, requests, strict=True):
        pair = identifiers.setdefault((worker, key), len(identifiers))
        result.append((pair, size, start, duration))
    return result


def replay_coalescing(document):
    """Replay origin work at identical arrivals with and without overlap sharing."""
    versioned(document)
    required = {"version", "requests"}
    optional = {"wait_budget_ms", "max_extra_latency_ms", "worker_ids"}
    if not required <= document.keys() <= required | optional:
        raise ValueError("coalescing replay requires a versioned request trace")
    wait = document.get("wait_budget_ms")
    if "wait_budget_ms" in document and (type(wait) is not int or not 0 <= wait <= MAX_MILLISECONDS):
        raise ValueError("shared wait must be whole milliseconds within range")
    limit = document.get("max_extra_latency_ms")
    if "max_extra_latency_ms" in document and (type(limit) is not int or not 0 <= limit <= MAX_MILLISECONDS):
        raise ValueError("maximum added latency must be whole milliseconds within range")
    requests = document["requests"]
    validate_trace(requests)
    workers = document.get("worker_ids")
    if "worker_ids" in document:
        if not isinstance(workers, list) or len(workers) != len(requests):
            raise ValueError("worker IDs must align with ordered requests")
        if any(type(worker) is not int or not 0 <= worker <= MAX_KEY for worker in workers):
            raise ValueError("worker IDs must be opaque nonnegative 32-bit integers")
    standalone, before = scheduled_work(requests, coalesce=False)
    shared = sharing_results(requests, standalone, before, wait, limit)
    report = dict(version=1, kind="projected", requests=len(requests), standalone=standalone, **shared)
    if workers is not None:
        count = len(set(workers))
        if count == 1:
            from copy import deepcopy

            local = deepcopy(shared)
        else:
            local = sharing_results(worker_requests(requests, workers), standalone, before, wait, limit)
        report["worker_local"] = dict(local, workers=count)
    return report
