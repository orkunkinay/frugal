"""Bound shared high-water usage from aligned component extrema."""

from decimal import localcontext

from .data import ZERO, identifier, number, utc_timestamp, utc_window, versioned


def extrema(value):
    if value is None:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 2 or None in value:
        raise ValueError("supply a reviewed floor and peak, or null")
    floor, peak = map(number, value)
    if floor > peak:
        raise ValueError("a peak cannot be below the component floor")
    return floor, peak


def scope_peaks(buckets, window):
    if not isinstance(buckets, list) or not 1 <= len(buckets) <= 366:
        raise ValueError("provide 1–366 aligned buckets per billed scope")
    through = window["start"]
    common_high = added_high = combined_low = combined_high = ZERO
    complete_common = complete_added = True
    for row in buckets:
        if not isinstance(row, dict) or row.keys() != {"through", "common", "added"}:
            raise ValueError("a peak bucket requires a closing time, common and added extrema")
        end = row["through"]
        utc_timestamp(end)
        if not through < end <= window["end"]:
            raise ValueError("peak buckets must increase within the reviewed window")
        through = end
        common, added = extrema(row["common"]), extrema(row["added"])
        complete_common = complete_common and common is not None
        complete_added = complete_added and added is not None
        common_floor, common_peak = common or (ZERO, ZERO)
        added_floor, added_peak = added or (ZERO, ZERO)
        common_high = max(common_high, common_peak)
        added_high = max(added_high, added_peak)
        # A component reaches its peak while the other remains at or above its floor.
        combined_low = max(combined_low, common_peak + added_floor, common_floor + added_peak)
        combined_high = max(combined_high, common_peak + added_peak)
    if through != window["end"]:
        complete_common = complete_added = False
    return common_high, added_high, combined_low, combined_high, complete_common, complete_added


def bound_peak_overlay(document):
    versioned(document)
    if document.keys() != {"version", "scope", "unit", "coverage", "window", "scopes"}:
        raise ValueError("provide scope, unit, coverage, window and independently billed scopes")
    scope, unit = (identifier(document[key]) for key in ("scope", "unit"))
    window = utc_window(document["window"])
    coverage = document["coverage"]
    if coverage not in ("complete", "partial"):
        raise ValueError("peak overlays require explicit coverage")
    scopes = document["scopes"]
    if not isinstance(scopes, dict) or not 1 <= len(scopes) <= 64:
        raise ValueError("provide 1–64 independently billed scope aliases")

    with localcontext() as context:
        context.prec = 96
        common = added = low = high = ZERO
        complete_common = complete_added = coverage == "complete"
        for name, buckets in scopes.items():
            identifier(name)
            common_peak, added_peak, minimum, maximum, common_known, added_known = scope_peaks(buckets, window)
            common += common_peak
            added += added_peak
            low += minimum
            high += maximum
            complete_common = complete_common and common_known
            complete_added = complete_added and added_known
        combined_known = complete_common and complete_added
        baseline = dict(low=common, high=common if complete_common else None)
        combined = dict(low=low, high=high if combined_known else None)
        increase = dict(low=low - common, high=high - common if combined_known else None) if complete_common else None
        return dict(version=1, kind="projected", scope=scope, unit=unit, window=window,
                    coverage="complete" if combined_known else "partial", baseline_peak=baseline, combined_peak=combined,
                    increase=increase, unpaired_high=(common + added) if combined_known else None)
