"""Benchmark-only coalescing for an already authorized, bounded batch."""


def read_batch(keys, cache, authority, fetch, *, max_age):
    if not keys:
        return []
    if len(keys) > 32 or type(max_age) is not int or max_age < 0:
        raise ValueError("batch requires at most 32 requests and a nonnegative age limit")
    unique = tuple(dict.fromkeys(keys))
    snapshot = authority(unique)
    if snapshot is not None:
        age, revisions = snapshot
        if type(age) is int and 0 <= age <= max_age and all(revisions.get(key) is not None for key in unique):
            return [cache.get(key, revisions[key], lambda key=key: fetch(key, revisions[key])) for key in keys]
    return [fetch(key, None) for key in keys]
