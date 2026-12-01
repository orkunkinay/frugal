"""In-process prototype for bounded reuse of immutable, authorized resource versions."""

from collections import OrderedDict
from concurrent.futures import Future
from threading import Lock


class ConcurrentRevisionCache:
    def __init__(self, capacity):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("capacity must be a positive integer")
        self.capacity = capacity
        self.entries = OrderedDict()
        self.inflight = {}
        self.lock = Lock()
        self.peak_entries = 0
        self.peak_inflight = 0

    def get(self, key, fetch):
        with self.lock:
            if key in self.entries:
                self.entries.move_to_end(key)
                return self.entries[key]
            pending = self.inflight.get(key)
            leader = pending is None and len(self.inflight) < self.capacity
            if leader:
                pending = self.inflight[key] = Future()
                self.peak_inflight = max(self.peak_inflight, len(self.inflight))

        if pending is None:
            return fetch()
        if not leader:
            return pending.result()

        try:
            value = fetch()
        except BaseException as error:
            with self.lock:
                pending.set_exception(error)
                del self.inflight[key]
            raise
        with self.lock:
            self.entries[key] = value
            if len(self.entries) > self.capacity:
                self.entries.popitem(last=False)
            self.peak_entries = max(self.peak_entries, len(self.entries))
            pending.set_result(value)
            del self.inflight[key]
        return value
