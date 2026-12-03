"""Review a static route publication against an independent required inventory."""

from hashlib import sha256

from .data import as_json, identifier, versioned

MAX_ROUTES = 16_384
MAX_KEY_BYTES = 1024


def route_keys(raw):
    if not isinstance(raw, list) or len(raw) > MAX_ROUTES:
        raise ValueError("route inventories require arrays of up to 16384 keys")
    keys = set()
    for key in raw:
        if (not isinstance(key, str) or not key or key != key.strip() or not key.isprintable()
                or len(key.encode("utf-8")) > MAX_KEY_BYTES):
            raise ValueError("route keys must be nonempty printable strings of at most 1024 bytes")
        if key in keys:
            raise ValueError("duplicate route key")
        keys.add(key)
    return keys


def fingerprint(keys):
    return sha256(as_json(sorted(keys), compact=True).encode("utf-8")).hexdigest()


def review_route_publication(document):
    versioned(document)
    scope = identifier(document.get("scope"))
    reference, publication = document.get("reference"), document.get("publication")
    if not isinstance(reference, dict) or not isinstance(publication, dict):
        raise ValueError("use an independent reference and a publication inventory")
    generation = identifier(reference.get("generation"))
    actual = publication.get("generation")
    generation_match = None if actual is None else identifier(actual) == generation
    coverage = publication.get("coverage")
    if coverage not in ("complete", "partial"):
        raise ValueError("publication coverage must be complete or partial")
    complete = coverage == "complete"
    required, candidate = route_keys(reference.get("route_keys")), route_keys(publication.get("route_keys"))
    missing = len(required - candidate)
    extra = len(candidate - required)
    if generation_match is False or extra or (complete and missing):
        status = "fail"
    elif generation_match is None or not complete:
        status = "unresolved"
    else:
        status = "pass"
    expected_hash = fingerprint(required)
    actual_hash = None
    if complete:
        actual_hash = expected_hash if not missing and not extra else fingerprint(candidate)
    return dict(version=1, scope=scope, coverage=coverage, status=status,
                generation_match=generation_match, reference_sha256=expected_hash,
                counts=dict(required=len(required), observed=len(candidate),
                            missing=missing if complete or not missing else None, unexpected=extra),
                output_sha256=dict(public_routes=actual_hash))
