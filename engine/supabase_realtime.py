"""Combine reviewed Supabase Realtime usage on its billing basis."""

from .data import identifier, number, utc_timestamp, utc_window, versioned

MESSAGE_CLASSES = ("postgres_deliveries", "broadcast_sends", "broadcast_deliveries", "other_rated_messages")
METERS = ("realtime_messages", "realtime_peak_connections")
INPUT_FIELDS = {"version", "kind", "scope", "source", "account", "profile", "window", "messages", "connections"}


def reviewed_counter(raw):
    if raw is None:
        return None
    value = number(raw)
    if value != value.to_integral_value():
        raise ValueError("Realtime quantities require whole units")
    return int(value)


def coverage(raw):
    if raw not in ("complete", "partial"):
        raise ValueError("Realtime inputs require explicit coverage")
    return raw == "complete"


def rated_messages(raw):
    if not isinstance(raw, dict) or raw.keys() != {"coverage", "counts"}:
        raise ValueError("provide disjoint Realtime message classes and their coverage")
    complete = coverage(raw["coverage"])
    counts = raw["counts"]
    if not isinstance(counts, dict) or counts.keys() != set(MESSAGE_CLASSES):
        raise ValueError("provide every named Realtime message count or null")
    values = [reviewed_counter(counts[name]) for name in MESSAGE_CLASSES]
    return sum(value for value in values if value is not None), complete and None not in values


def rated_peaks(raw, window):
    if not isinstance(raw, dict) or raw.keys() != {"coverage", "projects", "buckets"}:
        raise ValueError("provide Realtime project membership, peak buckets and coverage")
    complete = coverage(raw["coverage"])
    projects = raw["projects"]
    if not isinstance(projects, list) or not 1 <= len(projects) <= 64:
        raise ValueError("provide 1–64 Realtime project aliases")
    peaks = dict.fromkeys(identifier(name) for name in projects)
    if len(peaks) != len(projects):
        raise ValueError("Realtime project aliases must be unique")
    buckets = raw["buckets"]
    if not isinstance(buckets, list) or not 1 <= len(buckets) <= 366:
        raise ValueError("provide 1–366 Realtime connection peak buckets")

    through = window["start"]
    for bucket in buckets:
        if not isinstance(bucket, dict) or bucket.keys() != {"through", "peaks"}:
            raise ValueError("each bucket needs a closing time and peaks by project")
        end = bucket["through"]
        utc_timestamp(end)
        if not through < end <= window["end"]:
            raise ValueError("Realtime buckets must increase within the reviewed cycle")
        through = end
        readings = bucket["peaks"]
        if not isinstance(readings, dict) or readings.keys() - peaks.keys():
            raise ValueError("a Realtime peak belongs to an undeclared project")
        complete = complete and len(readings) == len(peaks)
        for project, reading in readings.items():
            value = reviewed_counter(reading)
            if value is None:
                complete = False
            else:
                prior = peaks[project]
                peaks[project] = value if prior is None else max(value, prior)
    return sum(peak for peak in peaks.values() if peak is not None), complete and through == window["end"]


def rate_realtime(document):
    versioned(document)
    if document.keys() - {"budget"} != INPUT_FIELDS or document["kind"] not in ("measured", "projected"):
        raise ValueError("provide measured or projected Supabase Realtime evidence")
    scope, source, account, profile = (identifier(document[key]) for key in ("scope", "source", "account", "profile"))
    window = utc_window(document["window"])
    counts = (rated_messages(document["messages"]), rated_peaks(document["connections"], window))
    usage, bounds = {}, {}
    for meter, (lower, complete) in zip(METERS, counts, strict=True):
        key = f"{account}/{meter}"
        number(lower)
        usage[key] = dict(unit="count", value=lower if complete else None)
        if not complete:
            bounds[key] = dict(low=lower, high=None)
    result = dict(version=1, kind=document["kind"], scope=scope, source=source, window=window, currency="USD",
                  accounts={account: profile}, coverage="partial" if bounds else "complete",
                  usage=usage, usage_bounds=bounds)
    if "budget" in document:
        result["budget"] = number(document["budget"])
    return result
