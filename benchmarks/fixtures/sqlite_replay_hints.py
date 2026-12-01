"""Bounded in-process hints for the benchmark-only SQLite replay probe."""

from collections import OrderedDict
from threading import Lock

from benchmarks.fixtures.sqlite_replay_probe import admit as probe
from runtime.governor import digest


class ReplayHints:
    def __init__(self, capacity):
        if type(capacity) is not int or capacity < 1:
            raise ValueError("positive hint capacity is required")
        self.capacity = capacity
        self.entries = OrderedDict()
        self.lock = Lock()
        self.peak = 0

    def admit(self, governor, operation, key):
        if not isinstance(key, str) or not 1 <= len(key) <= 256:
            return governor.admit(operation, key)
        fingerprint = digest(key)
        with self.lock:
            known = fingerprint in self.entries
        decision = probe(governor, operation, key) if known else governor.admit(operation, key)
        if decision.status in {"admitted", "duplicate"}:
            with self.lock:
                self.entries[fingerprint] = None
                self.entries.move_to_end(fingerprint)
                if len(self.entries) > self.capacity:
                    self.entries.popitem(last=False)
                self.peak = max(self.peak, len(self.entries))
        return decision
