"""Normalize observed counters and project an explicit billing cycle."""

from collections import defaultdict
from decimal import localcontext
from statistics import median

from .cost import quote
from .data import ZERO, calendar_date, currency_code, number, versioned


def metrics(data):
    output = {}
    for key, item in data.items():
        unit = item["unit"]
        if not isinstance(unit, str) or not unit:
            raise ValueError("metrics require a unit")
        value = item["value"]
        output[key] = dict(unit=unit, value=None if value is None else number(value))
    return output


def measurement(value):
    versioned(value)
    if not value["scope"] or not value["source"]:
        raise ValueError("measurements require billing scope and source")
    coverage = value.get("coverage", "partial")
    if coverage not in {"partial", "complete"}:
        raise ValueError("invalid measurement coverage")
    output = dict(kind="measured", scope=value["scope"], workload=value.get("workload"),
                  coverage=coverage, usage=metrics(value["usage"]), source=value["source"])
    if "cost" in value:
        output["pricing"] = dict(currency=currency_code(value["cost"]["currency"]),
                                 modeled_total=number(value["cost"]["value"]), stale=[])
    return output


def forecast(series, profiles=None, as_of=None):
    with localcontext() as context:
        context.prec = 64
        return _forecast(versioned(series), profiles, as_of)


def _forecast(series, profiles, as_of):
    start = calendar_date(series["start"])
    end = calendar_date(series["end"])
    if end <= start or not series["source"] or not series["scope"]:
        raise ValueError("forecast requires an ordered cycle, scope and measurement source")
    points = series["points"]
    if not points or len(points) > 366:
        raise ValueError("forecast requires 1–366 fully reported snapshots")
    history = defaultdict(list)
    previous = start
    for point in points:
        through = calendar_date(point["through"])
        if not previous < through <= end:
            raise ValueError("snapshot dates must increase within the cycle")
        previous = through
        for key, item in metrics(point["usage"]).items():
            if item["value"] is not None:
                history[key].append((through, item["unit"], item["value"]))
    cutoff = previous
    meter_results = {}
    projected = {label: {} for label in ("low", "expected", "high")}
    limits = metrics(series.get("limits", {}))
    for key in sorted(set(history) | set(limits)):
        observations = history[key]
        limit = limits.get(key)
        if not observations or observations[-1][0] != cutoff:
            meter_results[key] = dict(status="missing at latest complete snapshot")
            continue
        latest, unit, current = observations[-1]
        if any(item[1] != unit for item in observations) or (limit and limit["unit"] != unit):
            raise ValueError("units changed in cumulative observations")
        intervals = []
        prior_day, prior_total = start, ZERO
        for day, _, amount in observations:
            if amount < prior_total:
                raise ValueError("cumulative usage fell; use a single cycle and consistent source")
            intervals.append(((day - prior_day).days, (amount - prior_total) / (day - prior_day).days))
            prior_day, prior_total = day, amount
        lifetime = current / (latest - start).days
        observed_rates = [rate for _, rate in intervals[-7:]]
        expected = median(observed_rates)
        rates = dict(low=min(lifetime, *observed_rates), expected=expected, high=max(lifetime, *observed_rates))
        for label, rate in rates.items():
            value = current + rate * (end - cutoff).days
            projected[label][key] = dict(unit=unit, value=value.quantize(number("1e-18")))
        anomaly = None
        historical = intervals[-8:-1]
        if len(historical) >= 4 and all(days == intervals[-1][0] for days, _ in historical):
            reference = median([rate for _, rate in historical])
            mad = median([abs(rate - reference) for _, rate in historical])
            latest_rate = observed_rates[-1]
            anomaly = latest_rate > reference + max(4 * mad, reference / 2)
        meter_results[key] = dict(status="projected", current=current, unit=unit, rate_per_day=rates,
                                  upward_anomaly=anomaly, sparse=len(intervals) < 3)
        if limit and limit["value"] is not None:
            remaining = max(ZERO, limit["value"] - current)
            days = None if not expected else remaining / expected
            meter_results[key].update(remaining=remaining, limit_reached=current >= limit["value"],
                                      days_to_limit=ZERO if not remaining else days,
                                      within_cycle=not remaining or (days is not None and days <= (end - cutoff).days))

    bills = {}
    budget = None
    if profiles is not None and "accounts" in series:
        keys = series["billable_meters"]
        if not isinstance(keys, dict) or not keys:
            raise ValueError("expected billable meters mapped to units")
        for label, usage in projected.items():
            meters = {key: usage.get(key, {"value": None, "unit": unit}) for key, unit in keys.items()}
            if any(meters[key]["unit"] != unit for key, unit in keys.items()):
                raise ValueError("forecast meter unit differs from billing scope")
            bills[label] = quote(profiles, series["accounts"], meters, series["currency"], as_of)
        if "budget" in series:
            cap = number(series["budget"])
            budget = {"limit": cap, "days_to_limit": {}, "status": {}}
            for label, bill in bills.items():
                result = None
                status = "unknown"
                if bill["modeled_total"] is not None and not bill["stale"] and series.get("coverage") == "complete":
                    status = "beyond_cycle"
                    if bill["modeled_total"] >= cap:
                        status = "reaches_limit"
                        lo, hi = 0, (end - cutoff).days
                        while lo < hi:
                            middle = (lo + hi) // 2
                            at_day = {
                                key: dict(unit=unit, value=(meter_results[key]["current"] +
                                          meter_results[key]["rate_per_day"][label] * middle).quantize(number("1e-18")))
                                for key, unit in keys.items()
                            }
                            current = quote(profiles, series["accounts"], at_day, series["currency"], as_of)
                            if current["modeled_total"] >= cap:
                                hi = middle
                            else:
                                lo = middle + 1
                        result = lo
                budget["days_to_limit"][label] = result
                budget["status"][label] = status
    return dict(version=1, kind="projected", scope=series["scope"], source=series["source"],
                cycle=dict(start=start, end=end, complete_through=cutoff,
                           unreported_days=max(0, (calendar_date(as_of) - cutoff).days) if as_of else None),
                meters=meter_results, projected=projected, pricing=bills, budget=budget)
