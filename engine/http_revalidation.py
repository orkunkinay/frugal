"""Replay HTTP response validation from reviewed representation evidence."""

from collections import OrderedDict

from .cache_replay import MAX_CAPACITIES, MAX_KEY, MAX_REQUESTS, MAX_RESPONSE_BYTES, replay_capacities, split_cache_scopes
from .data import versioned


def body_transfer(known, unknown):
    return dict(bytes=None if unknown else known, known_bytes=known, unknown_responses=unknown)


def retained_work(rows, capacity):
    recent = OrderedDict()
    lookups = hits = writes = evictions = skipped = 0
    if capacity:
        for identity, _, current in rows:
            if identity is None:
                continue
            lookups += 1
            if identity in recent:
                recent.move_to_end(identity)
                hits += 1
                skipped += current
            else:
                if len(recent) == capacity:
                    recent.popitem(last=False)
                    evictions += 1
                recent[identity] = None
                writes += 1
    return dict(capacity=capacity, renders=len(rows) - skipped, hashes=len(rows) - hits,
                lookups=lookups, hits=hits, writes=writes, evictions=evictions, peak_entries=len(recent))


def scope_work(scopes, capacities, shared):
    count = len(scopes)
    if count == 1:
        local = [shared]
    else:
        local = []
        for rows, _ in scopes.values():
            fit = len({identity for identity, _, _ in rows if identity is not None})
            local.append(replay_capacities(capacities, fit, lambda size: retained_work(rows, size)))
    result = []
    for rows in zip(*local, strict=True):
        capacity = rows[0]["capacity"]
        totals = {field: sum(row[field] for row in rows)
                  for field in ("renders", "hashes", "lookups", "hits", "writes", "evictions")}
        result.append(dict(capacity_per_scope=capacity, sum_of_scope_capacities=capacity * count,
                           sum_of_scope_peak_entries=sum(row["peak_entries"] for row in rows), **totals))
    return dict(scopes=count, retained=result)


def replay_revalidation(document):
    """Compare request handling, transfer, and bounded first-read retention."""
    versioned(document)
    required = {"version", "requests", "capacities"}
    if not required <= document.keys() <= required | {"scope_ids"}:
        raise ValueError("HTTP validation replay requires a versioned trace and capacities")
    capacities, rows = document["capacities"], document["requests"]
    if (not isinstance(capacities, list) or not 1 <= len(capacities) <= MAX_CAPACITIES
            or any(type(value) is not int or not 0 <= value <= MAX_REQUESTS for value in capacities)
            or any(left >= right for left, right in zip(capacities, capacities[1:]))):
        raise ValueError("select 1–16 increasing validator capacities from 0 to 20000 entries")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_REQUESTS:
        raise ValueError("HTTP validation replay requires 1–20000 ordered requests")

    identities = set()
    known_bytes, unknown_sizes = [0, 0], [0, 0]
    matching = 0
    for row in rows:
        if not isinstance(row, list) or len(row) != 3:
            raise ValueError("each request needs a version ID or null, body bytes or null, and a match flag")
        identity, size, current = row
        if identity is not None:
            if type(identity) is not int or not 0 <= identity <= MAX_KEY:
                raise ValueError("representation version IDs must be opaque nonnegative 32-bit integers or null")
            identities.add(identity)
        if type(current) is not bool:
            raise ValueError("a current client representation requires a boolean match flag")
        if size is None:
            unknown_sizes[current] += 1
        elif type(size) is int and 0 <= size <= MAX_RESPONSE_BYTES:
            known_bytes[current] += size
        else:
            raise ValueError("response body bytes must be a nonnegative integer within range or null")
        matching += current
    requests = len(rows)
    scopes = split_cache_scopes(rows, {}, document["scope_ids"]) if "scope_ids" in document else None
    retained = replay_capacities(capacities, len(identities), lambda size: retained_work(rows, size))
    report = dict(version=1, kind="projected", requests=requests,
                  full=dict(renders=requests, hashes=0, not_modified=0,
                            body=body_transfer(sum(known_bytes), sum(unknown_sizes))),
                  conditional_after_render=dict(renders=requests, hashes=requests, not_modified=matching,
                                                body=body_transfer(known_bytes[0], unknown_sizes[0])),
                  avoided_body=body_transfer(known_bytes[1], unknown_sizes[1]), retained=retained)
    if scopes is not None:
        report["scope_local"] = scope_work(scopes, capacities, retained)
    return report
