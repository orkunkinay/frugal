"""Protect the application retry boundary in a local SDK replay."""

from email.utils import parsedate_to_datetime


def outer_delay(headers, now, remaining):
    if remaining <= 0 or headers.get("x-should-retry", "").strip().lower() == "false":
        return None
    raw = headers.get("retry-after", "").strip()
    delay = 0
    if raw.isascii() and raw.isdigit():
        significant = raw.lstrip("0")
        if len(significant) > 18:
            return None
        delay = int(significant or "0")
    elif raw:
        try:
            date = parsedate_to_datetime(raw)
            if date.tzinfo is not None:
                delay = max(0, date.timestamp() - now)
        except (ValueError, OverflowError, OSError):
            pass
    return delay if delay < remaining else None
