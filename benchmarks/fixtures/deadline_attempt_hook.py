"""Check a monotonic operation deadline before reserving another attempt."""

import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar

from .model_attempt_cap import AttemptBoundary
from .model_operation_deadline import attempt_scope


class DeadlineAttemptBoundary(AttemptBoundary):
    def __init__(self):
        super().__init__()
        self._timer = ContextVar("transport_attempt_deadline", default=None)

    @asynccontextmanager
    async def scope_with_deadline(self, allowance, when):
        async with attempt_scope(self, allowance, when) as timer:
            token = self._timer.set(timer)
            try:
                yield timer
            finally:
                self._timer.reset(token)

    async def authorize(self, request):
        timer = self._timer.get()
        when = None if timer is None else timer.when()
        if when is not None and asyncio.get_running_loop().time() >= when:
            raise self.denial("transport would start after the operation deadline")
        await super().authorize(request)
