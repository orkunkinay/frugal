"""Model Cloudflare Queue operation counts for reviewed message cohorts."""

from .data import identifier, number, versioned

CHUNK_BYTES = 64000
MAX_MESSAGE_BYTES = 128000
STAGES = ("writes", "reads", "deletes")


def whole(value):
    amount = number(value)
    if amount != amount.to_integral_value():
        raise ValueError("queue quantities require whole values")
    return int(amount)


def chunk_bounds(cohort):
    payload = whole(cohort["payload_bytes"])
    metadata = cohort.get("metadata_bytes", {"low": 0, "high": None})
    if not isinstance(metadata, dict) or metadata.keys() != {"low", "high"}:
        raise ValueError("metadata requires lower and upper byte bounds")
    low = whole(metadata["low"])
    high = None if metadata["high"] is None else whole(metadata["high"])
    if high is not None and low > high:
        raise ValueError("metadata byte bounds must be ordered")
    if payload + low > MAX_MESSAGE_BYTES:
        raise ValueError("accepted message minimum exceeds 128000 bytes")
    maximum = MAX_MESSAGE_BYTES if high is None else min(MAX_MESSAGE_BYTES, payload + high)

    def chunks(total):
        return max(1, (total + CHUNK_BYTES - 1) // CHUNK_BYTES)

    return chunks(payload + low), chunks(maximum)


def replay_queue_operations(document):
    versioned(document)
    scope = identifier(document["scope"])
    coverage = document["coverage"]
    if coverage not in ("complete", "partial"):
        raise ValueError("queue coverage must be complete or partial")
    cohorts = document["cohorts"]
    if not isinstance(cohorts, list) or len(cohorts) > 20000:
        raise ValueError("provide at most 20,000 queue cohorts")
    empty = document.get("empty_pull_reads")
    empty = whole(empty) if empty is not None else None
    totals = {stage: [0, 0] for stage in STAGES}
    for cohort in cohorts:
        minimum, maximum = chunk_bounds(cohort)
        messages = whole(cohort["messages"])
        actions = cohort["operations"]
        if not isinstance(actions, dict) or actions.keys() != set(STAGES):
            raise ValueError("each cohort requires per-message writes, reads and deletions")
        for stage in STAGES:
            count = messages * whole(actions[stage])
            totals[stage][0] += count * minimum
            totals[stage][1] += count * maximum
    if empty is not None:
        totals["reads"][0] += empty
        totals["reads"][1] += empty
    operations = {stage: dict(low=low, high=high if coverage == "complete"
                             and (stage != "reads" or empty is not None) else None)
                  for stage, (low, high) in totals.items()}
    low = sum(row["low"] for row in operations.values())
    high = sum(row["high"] for row in operations.values()) if coverage == "complete" and empty is not None else None
    number(low)
    if high is not None:
        number(high)
    return dict(version=1, kind="projected", scope=scope, coverage=coverage, empty_pull_reads=empty,
                operations=operations, standard_operations=low if low == high else None,
                standard_operations_bounds=dict(low=low, high=high))
