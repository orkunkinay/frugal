"""Prototype choosing a pull cadence without weakening any trace's wait targets."""

from bisect import bisect_right

from benchmarks.fixtures.empty_queue_pacing import PollPace


def replay(trace, cadence):
    arrivals, capacity, horizon, outage, _, _ = trace
    mode, maximum = cadence
    pace = PollPace(1, maximum) if mode == "backoff" else None
    count = len(arrivals)
    now = committed = empty = 0
    waits = []
    while True:
        if outage is not None and now >= outage[0]:
            now = outage[1]
            if pace is not None:
                pace = PollPace(1, maximum)
            outage = None
        if now >= horizon and committed == count:
            break
        ready = bisect_right(arrivals, now, lo=committed, hi=min(count, committed + capacity))
        completed = ready - committed
        waits.extend(now - stamp for stamp in arrivals[committed:ready])
        empty += completed == 0
        committed = ready
        now += pace.after_poll(completed) if pace is not None else maximum

    waits.sort()
    percentile_rank = (95 * committed + 99) // 100
    return dict(empty_reads=empty, p95_wait=waits[percentile_rank - 1] if waits else 0,
                maximum_wait=waits[-1] if waits else 0, committed=committed, complete=committed == count)


def choose_cadence(traces, choices):
    winning_score = None
    result = dict(selected=None, outcomes=[], empty_reads=None)
    for cadence in choices:
        outcomes = []
        for trace in traces:
            row = replay(trace, cadence)
            if not row["complete"] or row["p95_wait"] > trace[4] or row["maximum_wait"] > trace[5]:
                break
            outcomes.append(row)
        if len(outcomes) != len(traces):
            continue
        total = sum(row["empty_reads"] for row in outcomes)
        worst = max(row["maximum_wait"] for row in outcomes)
        score = total, worst, cadence
        if winning_score is None or score < winning_score:
            result = dict(selected=list(cadence), outcomes=outcomes, empty_reads=total)
            winning_score = score
    return result
