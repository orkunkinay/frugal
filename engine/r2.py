"""Normalize bounded, offline Cloudflare R2 operations evidence."""

from decimal import localcontext

from .data import ZERO, identifier, number, utc_window, versioned, window_seconds
from .imports import cloudflare_export_rows

CLASS_ACTIONS = {
    "class_a_attempts": (
        "ListBuckets", "PutBucket", "ListObjects", "PutObject", "CopyObject", "CompleteMultipartUpload",
        "CreateMultipartUpload", "LifecycleStorageTierTransition", "ListMultipartUploads", "UploadPart",
        "UploadPartCopy", "ListParts", "PutBucketEncryption", "PutBucketCors", "PutBucketLifecycleConfiguration",
    ),
    "class_b_attempts": (
        "HeadBucket", "HeadObject", "GetObject", "UsageSummary", "GetBucketEncryption", "GetBucketLocation",
        "GetBucketCors", "GetBucketLifecycleConfiguration",
    ),
    "free_action_attempts": ("DeleteObject", "DeleteBucket", "AbortMultipartUpload"),
}
UNCLASSIFIED = "unclassified_attempts"
OPERATION_CLASSES = {action: category for category, actions in CLASS_ACTIONS.items() for action in actions}


def operations_snapshot(document):
    """Report observed request groups without determining their billed totals."""
    versioned(document)
    if set(document) != {"version", "account", "scope", "window", "group_limit", "response"}:
        raise ValueError("expected a reviewed R2 operation analytics envelope")
    account, scope = (identifier(document[key]) for key in ("account", "scope"))
    period = utc_window(document["window"])
    if window_seconds(period) > 31 * 86400:
        raise ValueError("R2 operation analytics windows cannot exceed 31 days")
    limit = document["group_limit"]
    if type(limit) is not int or not 1 <= limit <= 10000:
        raise ValueError("R2 operation group limit must be between 1 and 10000")
    try:
        rows = cloudflare_export_rows(document["response"], "r2OperationsAdaptiveGroups")
    except (AttributeError, KeyError, TypeError):
        raise ValueError("invalid R2 Analytics response") from None
    if not isinstance(rows, list) or len(rows) > limit:
        raise ValueError("R2 operation groups exceed the recorded limit")
    totals = {category: [] for category in (*CLASS_ACTIONS, UNCLASSIFIED)}
    seen, actions = set(), {}
    missing = 0
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"dimensions", "sum"}
                or not isinstance(row["dimensions"], dict) or set(row["dimensions"]) != {"actionType"}
                or not isinstance(row["sum"], dict) or set(row["sum"]) != {"requests"}):
            raise ValueError("R2 operation groups must use only actionType and sum.requests")
        action, count = row["dimensions"]["actionType"], row["sum"]["requests"]
        if action is not None and (not isinstance(action, str) or not 1 <= len(action) <= 128):
            raise ValueError("invalid R2 operation action")
        if action in seen:
            raise ValueError("R2 operations require one group per action")
        seen.add(action)
        amount = None if count is None else number(count)
        category = OPERATION_CLASSES.get(action, UNCLASSIFIED)
        totals[category].append(amount)
        if category != UNCLASSIFIED:
            actions[action] = amount
        missing += amount is None

    truncated = len(rows) == limit
    unclassified = len(totals[UNCLASSIFIED])
    estimates = {}
    with localcontext() as context:
        context.prec = 72
        for category, held in totals.items():
            numeric = [value for value in held if value is not None]
            known = sum(numeric, ZERO) if numeric else None
            complete = len(numeric) == len(held) and not truncated and (not unclassified or category == UNCLASSIFIED)
            estimates[category] = dict(unit="count", value=known if complete else None, known_value=known)
    usage = {f"{account}/{family}_class_{code}": dict(unit="count", value=None)
             for family in ("standard", "infrequent") for code in ("a", "b")}
    return dict(version=1, kind="observability", evidence="inferred", source="Cloudflare R2 GraphQL Analytics",
                scope=scope, window=period, sampling="adaptive", coverage="partial", usage=usage, estimates=estimates,
                actions=actions, possibly_truncated=truncated, unclassified_groups=unclassified,
                missing_request_groups=missing)
