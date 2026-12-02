"""Share a transport attempt budget within an asynchronous operation."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass


class AttemptDenied(RuntimeError):
    """The request has no available local attempt reservation."""


@dataclass
class Allowance:
    remaining: int


class AttemptBoundary:
    denial = AttemptDenied

    def __init__(self):
        self._allowance = ContextVar("transport_attempt_allowance", default=None)

    @contextmanager
    def scope(self, attempts):
        if type(attempts) is not int or attempts < 0:
            raise ValueError("attempt allowance must be a nonnegative integer")
        if self._allowance.get() is not None:
            raise ValueError("an active operation already owns its attempt allowance")
        token = self._allowance.set(Allowance(attempts))
        try:
            yield
        finally:
            self._allowance.reset(token)

    async def authorize(self, _request):
        allowance = self._allowance.get()
        if allowance is None or not allowance.remaining:
            raise AttemptDenied("transport attempt is outside the local allowance")
        # No suspension between the allowance check and reservation on this event loop.
        allowance.remaining -= 1
