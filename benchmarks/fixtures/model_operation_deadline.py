"""Pair the local attempt reservation with a cooperative operation deadline."""

import asyncio
from contextlib import asynccontextmanager


@asynccontextmanager
async def attempt_scope(boundary, allowance, when):
    with boundary.scope(allowance):
        async with asyncio.timeout_at(when) as timer:
            yield timer
        if timer.expired():
            raise TimeoutError("operation finished after its deadline")
