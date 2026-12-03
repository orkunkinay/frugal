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
ACCESS_INTERFACES = ("API", "Public", "S3", "Workers")
ACCESS_EVENT_FIELDS = {"action", "interface", "status", "response_content_length"}
ACCESS_LIST_ACTIONS = {"ListObjectsV1", "ListObjectsV2"}
DOCUMENTED_CLASS_A_FAILURES = {(400, "BadDigest"), (412, "PreconditionFailed")}
AUTHENTICATION_EXCLUSIONS = {
    (401, "Unauthorized"), (403, "AccessDenied"), (403, "ExpiredRequest"),
    (403, "RequestTimeTooSkewed"), (403, "SignatureDoesNotMatch"),
}


def unmeasured_operation_usage(account):
    return {f"{account}/{family}_class_{code}": dict(unit="count", value=None)
            for family in ("standard", "infrequent") for code in ("a", "b")}


def access_label(value):
    if value is not None and (not isinstance(value, str) or not 1 <= len(value) <= 128):
        raise ValueError("access evidence labels must be short strings or null")
    return value


def failure_class(action, status, error_code):
    response = status, error_code
    if action == "PutObject" and response in DOCUMENTED_CLASS_A_FAILURES:
        return "documented_class_a"
    if response in AUTHENTICATION_EXCLUSIONS:
        return "authentication_excluded"
    return "unresolved"


def failed_responses(document, account, scope, period):
    if not isinstance(document, dict) or document.keys() != {"account", "scope", "window", "groups"}:
        raise ValueError("expected reviewed failure groups and linked scope")
    if document["account"] != account or document["scope"] != scope or utc_window(document["window"]) != period:
        raise ValueError("failure response groups must match account, scope and window")
    groups = document["groups"]
    if not isinstance(groups, list) or len(groups) > 10000:
        raise ValueError("provide at most 10000 redacted failure groups")
    counts = dict(documented_class_a=0, authentication_excluded=0, unresolved=0)
    seen = set()
    for row in groups:
        if not isinstance(row, dict) or row.keys() != {"action", "status", "error_code", "count"}:
            raise ValueError("failure groups require only action, status, error code and count")
        action, code = access_label(row["action"]), access_label(row["error_code"])
        status, amount = row["status"], number(row["count"])
        if type(status) is not int or not 400 <= status < 600 or amount != amount.to_integral_value():
            raise ValueError("failure groups require an HTTP error status and a whole response count")
        identity = action, status, code
        if identity in seen:
            raise ValueError("failure groups must not repeat an action, status and error code")
        seen.add(identity)
        counts[failure_class(*identity)] += int(amount)
    return dict(physical_responses=sum(counts.values()), **counts)


def access_log_snapshot(document):
    """Describe supplied best-effort events without assigning billing quantities."""
    versioned(document)
    required = {"version", "account", "scope", "window", "events"}
    if not required <= document.keys() <= required | {"failure_responses"}:
        raise ValueError("expected a redacted R2 Data Access Logs envelope")
    account, scope = (identifier(document[key]) for key in ("account", "scope"))
    period = utc_window(document["window"])
    events = document["events"]
    if not isinstance(events, list) or len(events) > 10000:
        raise ValueError("provide at most 10000 redacted access events")

    classes = dict.fromkeys((name.removesuffix("_attempts") for name in (*CLASS_ACTIONS, UNCLASSIFIED)), 0)
    interfaces = dict.fromkeys((*ACCESS_INTERFACES, "unrecognized"), 0)
    modified = unavailable_status = unknown_length = known_length = 0
    for event in events:
        if not isinstance(event, dict) or event.keys() != ACCESS_EVENT_FIELDS:
            raise ValueError("access log events require only redacted action, interface, status and length")
        action, interface = access_label(event["action"]), access_label(event["interface"])
        action = "ListObjects" if action in ACCESS_LIST_ACTIONS else action
        category = OPERATION_CLASSES.get(action, UNCLASSIFIED).removesuffix("_attempts")
        classes[category] += 1
        interfaces[interface if interface in ACCESS_INTERFACES else "unrecognized"] += 1

        status = event["status"]
        if status is not None and (type(status) is not int or not 100 <= status < 400):
            raise ValueError("access log status must be below 400 or unavailable")
        modified += status == 304
        unavailable_status += status is None

        value = event["response_content_length"]
        length = ZERO if value is None else number(value)
        if length != length.to_integral_value():
            raise ValueError("declared content length must be whole bytes")
        unknown_length += length == 0
        known_length += int(length)

    report = dict(version=1, kind="observability", evidence="measured-export-counts", coverage="partial",
                  source="Cloudflare R2 Data Access Logs", scope=scope, window=period, events=len(events),
                  action_classes=classes, interfaces=interfaces, not_modified=modified, status_unavailable=unavailable_status,
                  response_content_length=dict(known_nonzero_bytes=known_length, missing_or_zero=unknown_length),
                  usage=unmeasured_operation_usage(account))
    if "failure_responses" in document:
        report["failure_evidence"] = failed_responses(document["failure_responses"], account, scope, period)
    return report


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
    usage = unmeasured_operation_usage(account)
    return dict(version=1, kind="observability", evidence="inferred", source="Cloudflare R2 GraphQL Analytics",
                scope=scope, window=period, sampling="adaptive", coverage="partial", usage=usage, estimates=estimates,
                actions=actions, possibly_truncated=truncated, unclassified_groups=unclassified,
                missing_request_groups=missing)
