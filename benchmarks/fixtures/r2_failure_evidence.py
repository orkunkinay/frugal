"""Count outcomes with explicit R2 operation billing documentation."""

CLASS_A_FAILURES = {(400, "BadDigest"), (412, "PreconditionFailed")}
AUTHENTICATION_EXCLUSIONS = {
    (401, "Unauthorized"),
    (403, "AccessDenied"),
    (403, "ExpiredRequest"),
    (403, "RequestTimeTooSkewed"),
    (403, "SignatureDoesNotMatch"),
}


def review_failures(events):
    counts = dict(documented_class_a=0, authentication_excluded=0, unresolved=0)
    for action, status, code in events:
        response = status, code
        if action == "PutObject" and response in CLASS_A_FAILURES:
            counts["documented_class_a"] += 1
        elif response in AUTHENTICATION_EXCLUSIONS:
            counts["authentication_excluded"] += 1
        else:
            counts["unresolved"] += 1
    return counts
