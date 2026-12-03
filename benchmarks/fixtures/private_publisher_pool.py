"""Model an explicitly reviewed private-publisher window with fixed pool service time."""

from bisect import bisect_right
from functools import cache
from heapq import heapreplace
from itertools import combinations

from engine.cost import quote

PRICE_PROFILE = "supabase-realtime-pro-overages"
PRICE_DATE = "2026-12-03"


def schedule_checks(jobs, slots, check_ticks):
    free_at = [0] * slots
    completed = {}
    for at, publisher, send in sorted(jobs):
        finished = max(at, free_at[0]) + check_ticks
        heapreplace(free_at, finished)
        completed[publisher, send] = finished
    return completed


def replay(workload, sockets, price):
    subscribed = set(sockets)
    offers = sorted((at, publisher, send)
                    for publisher, (_, events) in enumerate(workload["arrivals"])
                    for send, at in enumerate(events))
    joins = [(start, publisher, -1) for publisher, (start, _) in enumerate(workload["arrivals"])
             if publisher in subscribed]
    requests = [row for row in offers if row[1] not in subscribed]
    checked = schedule_checks(joins + requests, workload["slots"], workload["check_ticks"])
    open_at = sorted(checked[publisher, -1] for publisher in sockets)
    delivered = []
    extra_copies, worst_wait = 0, 0
    for offered, publisher, send in offers:
        on_socket = publisher in subscribed
        at = (max(offered, checked[publisher, -1]) if on_socket else checked[publisher, send])
        extra_copies += bisect_right(open_at, at) - on_socket
        worst_wait = max(worst_wait, at - offered)
        delivered.append((at, publisher, send))
    ordered = ([(publisher, send) for _, publisher, send in sorted(delivered)] ==
               [(publisher, send) for _, publisher, send in offers])
    messages = len(offers) * (1 + workload["viewers"]) + extra_copies
    feasible = worst_wait <= workload["deadline"] and (ordered or not workload["global_order"])
    return dict(sockets=list(sockets), checks=len(checked), rated_messages=messages, peak=len(sockets),
                worst_wait=worst_wait, ordered=ordered, cents=price(messages, len(sockets)), feasible=feasible)


def compare_transports(workload, profiles):
    if not workload["reviewed"]:
        return dict(status="unknown", chosen=None, rest=None, websocket=None)
    publishers = len(workload["arrivals"])
    if not 1 <= publishers <= 8:
        raise ValueError("publisher capacity experiment supports 1–8 publishers")

    @cache
    def price(messages, peak):
        counts = dict(realtime_messages=workload["shared_messages"] + messages,
                      realtime_peak_connections=workload["shared_connections"] + peak)
        usage = {"organization/" + meter: dict(unit="count", value=value) for meter, value in counts.items()}
        bill = quote(profiles, {"organization": PRICE_PROFILE}, usage, "USD", PRICE_DATE)
        return int(bill["modeled_total"] * 100)

    options = [replay(workload, group, price) for size in range(publishers + 1)
               for group in combinations(range(publishers), size)]
    chosen = min((option for option in options if option["feasible"]),
                 key=lambda option: (option["cents"], option["checks"], option["worst_wait"], -option["peak"],
                                     option["sockets"]),
                 default=None)
    return dict(status="modeled" if chosen else "unavailable", chosen=chosen, rest=options[0], websocket=options[-1])
