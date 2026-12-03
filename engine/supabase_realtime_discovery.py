"""Identify explicit Supabase channel joins and HTTP broadcasts in source."""

import re

from .discovery import (
    JS_MEMBER_CALL, JS_NAME, MAX_SIGNALS_PER_FILE, direct_factory_initializer,
    js_boundary, member_references, uncomment_js,
)
from .providers import SUPABASE_REALTIME_BROADCAST, SUPABASE_REALTIME_SUBSCRIPTIONS

CHANNEL_BINDING = re.compile(rf"\bconst\s+(?P<name>{JS_NAME})\s*=\s*$")
MAX_CHANNEL_ALIASES = 16
MAX_CHAIN_CHARS = 2048


def transport_calls(code, start, limit):
    for _ in range(8):
        call = JS_MEMBER_CALL.match(code, start, limit)
        if not call or call["method"] not in {"on", "subscribe", "httpSend"}:
            break
        close = js_boundary(code, call.end(), limit, ")")
        if close is None or close == limit:
            break
        method = call["method"]
        if method == "subscribe":
            yield call.start("method"), SUPABASE_REALTIME_SUBSCRIPTIONS, "realtime-subscription"
        if method == "httpSend":
            yield call.start("method"), SUPABASE_REALTIME_BROADCAST, "realtime-http-broadcast"
            break
        start = close + 1


def channel_evidence(code, source, members):
    aliases, signals = {}, []
    truncated = False
    for member in members:
        start = member.end()
        limit = min(len(code), start + MAX_CHAIN_CHARS)
        channel = JS_MEMBER_CALL.match(code, start, limit)
        if channel is None or channel["method"] != "channel":
            continue
        close = js_boundary(code, channel.end(), limit, ")")
        if close is None or close == limit or not uncomment_js(source[channel.end():close]).strip():
            continue
        signals.extend(transport_calls(code, close + 1, limit))
        binding = CHANNEL_BINDING.search(code, max(0, member.start() - 256), member.start())
        if binding and direct_factory_initializer(code, channel):
            if len(aliases) == MAX_CHANNEL_ALIASES:
                truncated = True
            else:
                aliases[binding.start("name")] = binding["name"]
        if len(signals) > MAX_SIGNALS_PER_FILE:
            return signals[:MAX_SIGNALS_PER_FILE], True
    for declaration, name in aliases.items():
        refs, limited = member_references(code, name, declaration)
        truncated |= limited
        for ref in refs:
            start = ref.end()
            signals.extend(transport_calls(code, start, min(len(code), start + MAX_CHAIN_CHARS)))
            if len(signals) > MAX_SIGNALS_PER_FILE:
                return signals[:MAX_SIGNALS_PER_FILE], True
    return signals, truncated
