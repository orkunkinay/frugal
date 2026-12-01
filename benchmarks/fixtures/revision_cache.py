"""A benchmark-only cache for callers that already know the current version."""

from collections import OrderedDict


class RevisionCache:
    def __init__(self, capacity):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("cache capacity must be a positive integer")
        self.capacity = capacity
        self.entries = OrderedDict()

    def get(self, key, version, fetch):
        cached = self.entries.get(key)
        if cached is not None and cached[0] == version:
            self.entries.move_to_end(key)
            return cached[1]
        value = fetch()
        self.entries[key] = (version, value)
        self.entries.move_to_end(key)
        if len(self.entries) > self.capacity:
            self.entries.popitem(last=False)
        return value
