"""Keep a bounded per-request buffer of immutable diagnostic fields."""

from collections import deque


class DetailBuffer:
    def __init__(self, capacity, emit):
        if type(capacity) is not int or not 0 <= capacity <= 64:
            raise ValueError("capture capacity must be 0–64 snapshots")
        self.capacity = capacity
        self.emit = emit
        self.pending = deque()

    def capture(self, stage, state):
        snapshot = stage, state["version"], state["count"]
        if any(type(value) is not int for value in snapshot):
            raise ValueError("capture requires a fixed projection of integer fields")
        if not self.capacity:
            self.emit(snapshot)
            return
        if len(self.pending) == self.capacity:
            self.emit(self.pending[0])
            self.pending.popleft()
        self.pending.append(snapshot)

    def finish(self, keep):
        if keep:
            while self.pending:
                self.emit(self.pending[0])
                self.pending.popleft()
        else:
            self.pending.clear()
