"""Project rated Durable Object requests from reviewed event counts."""

from decimal import Context, Decimal, localcontext

from .data import identifier, number, versioned

FULL_REQUESTS = ("http_requests", "websocket_upgrades", "rpc_sessions", "alarm_invocations")
ELIGIBLE = "websocket_inbound_eligible"
UNCLASSIFIED = "websocket_inbound_unclassified"
COUNT_FIELDS = (*FULL_REQUESTS, ELIGIBLE, UNCLASSIFIED)
EQUIVALENT_PARTS = 20


def reviewed_count(value):
    amount = number(value)
    if amount != amount.to_integral_value():
        raise ValueError("Durable Object event counts require whole numbers")
    return int(amount)


def request_equivalents(parts):
    with localcontext(Context(prec=36)):
        return number(Decimal(parts) / EQUIVALENT_PARTS)


def rate_requests(document):
    versioned(document)
    if document.keys() != {"version", "scope", "counts"}:
        raise ValueError("provide version, scope and reviewed counts")
    scope = identifier(document["scope"])
    raw = document["counts"]
    if not isinstance(raw, dict) or raw.keys() != set(COUNT_FIELDS):
        raise ValueError("provide each disjoint Durable Object event count or null")
    counts = {key: reviewed_count(raw[key]) for key in COUNT_FIELDS if raw[key] is not None}
    unavailable = [key for key in COUNT_FIELDS if key not in counts]
    full = sum(counts.get(key, 0) for key in FULL_REQUESTS)
    confirmed = full * EQUIVALENT_PARTS + counts.get(ELIGIBLE, 0)
    low = request_equivalents(confirmed)
    high = None if unavailable else request_equivalents(confirmed + counts[UNCLASSIFIED])
    return dict(version=1, kind="projected", scope=scope, unit="count", unavailable_counts=unavailable,
                rated_requests=low if low == high else None, rated_requests_bounds=dict(low=low, high=high))
