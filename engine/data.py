"""Strict structured inputs and exact decimal serialization."""

from datetime import date, datetime
from decimal import Context, Decimal, InvalidOperation, localcontext
import json
from pathlib import Path
import re

ZERO = Decimal(0)
ONE = Decimal(1)
MAX_INPUT = 2 * 1024 * 1024


def load(path):
    with Path(path).open("rb") as stream:
        return decode_json(stream.read(MAX_INPUT + 1))


def decode_json(content):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON key")
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError("non-finite JSON number")

    if len(content) > MAX_INPUT:
        raise ValueError("input exceeds 2 MiB")
    return json.loads(content, parse_float=Decimal, parse_constant=reject_constant,
                      object_pairs_hook=unique)


def versioned(value):
    if not isinstance(value, dict) or type(value.get("version")) is not int or value["version"] != 1:
        raise ValueError("expected a JSON object with version 1")
    return value


def is_hex_digest(value, length):
    return isinstance(value, str) and len(value) == length and all(char in "0123456789abcdef" for char in value)


def commit_hash(value):
    if not is_hex_digest(value, 40):
        raise ValueError("experiment revisions require full commit hashes")
    return value


def number(value, *, signed=False):
    if isinstance(value, bool) or not isinstance(value, (int, str, Decimal)):
        raise ValueError("expected a decimal number")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        raise ValueError("invalid decimal number") from None
    if (not amount.is_finite() or amount.copy_abs() > Decimal("1e30") or
            amount.as_tuple().exponent < -30 or (amount < 0 and not signed)):
        raise ValueError("decimal must be finite and within the supported range and precision")
    return amount


def decimal_bound(value, *, upper=False):
    """Convert a rational endpoint outward at the supported decimal precision."""
    scale = 30
    mantissa, remainder = divmod(value.numerator * 10**scale, value.denominator)
    with localcontext(Context(prec=160)):
        return Decimal(mantissa + (upper and remainder != 0)).scaleb(-scale).normalize()


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", value):
        raise ValueError("invalid identifier")
    return value


def output_hashes(value):
    if not isinstance(value, dict) or len(value) > 16:
        raise ValueError("output fingerprints must map up to 16 names to SHA-256 digests")
    for key, digest in value.items():
        identifier(key)
        if digest is not None and not is_hex_digest(digest, 64):
            raise ValueError("output fingerprints require lowercase SHA-256 digests or null")
    return dict(value)


def workload_digest(value):
    if value is not None and not is_hex_digest(value, 64):
        raise ValueError("workload fingerprint requires a lowercase SHA-256 digest or null")
    return value


def calendar_date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ValueError("expected date in YYYY-MM-DD format")
    return date.fromisoformat(value)


def utc_timestamp(stamp):
    if not isinstance(stamp, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", stamp):
        raise ValueError("windows require UTC timestamps with seconds and a trailing Z")
    return datetime.fromisoformat(stamp[:-1])


def utc_window(value):
    if utc_timestamp(value["start"]) >= utc_timestamp(value["end"]):
        raise ValueError("window must end after it starts")
    return {key: value[key] for key in ("start", "end")}


def window_seconds(value):
    return int((utc_timestamp(value["end"]) - utc_timestamp(value["start"])).total_seconds())


def as_json(value, *, compact=False):
    def encode(item):
        if isinstance(item, Decimal):
            return format(item, "f")
        if isinstance(item, date):
            return item.isoformat()
        raise TypeError("unexpected output type")

    return json.dumps(value, default=encode, indent=None if compact else 2,
                      separators=(",", ":") if compact else None, sort_keys=True, ensure_ascii=True)


def currency_code(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Z]{3}", value):
        raise ValueError("expected an uppercase three-letter currency")
    return value
