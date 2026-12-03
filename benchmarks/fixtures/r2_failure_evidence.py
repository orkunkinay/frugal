"""Count outcomes with explicit R2 operation billing documentation."""

from engine.r2 import failure_class


def review_failures(events):
    counts = dict(documented_class_a=0, authentication_excluded=0, unresolved=0)
    for action, status, code in events:
        counts[failure_class(action, status, code)] += 1
    return counts
