"""Normalize observed counters and project an explicit billing cycle."""

from collections import defaultdict
from decimal import Decimal, localcontext
from fractions import Fraction
from statistics import median

from .cost import pricing_date, quote
from .data import (
    ZERO, calendar_date, currency_code, decimal_bound, number, output_hashes, utc_window, versioned, workload_digest,
)

FORECAST_QUANTUM = Decimal("1e-18")


def metrics(data):
    output = {}
    for key, item in data.items():
        unit = item["unit"]
        if not isinstance(unit, str) or not unit:
            raise ValueError("metrics require a unit")
        value = item["value"]
        output[key] = dict(unit=unit, value=None if value is None else number(value))
    return output


def usage_bounds(raw, usage):
    if not isinstance(raw, dict):
        raise ValueError("usage bounds require a meter mapping")
    normalized = {}
    for key, limits in raw.items():
        if key not in usage or usage[key]["value"] is not None:
            raise ValueError("usage bounds require a declared meter with an unavailable exact value")
        if not isinstance(limits, dict) or set(limits) != {"low", "high"} or limits["low"] is None:
            raise ValueError("usage bounds must have an ordered lower and upper endpoint")
        low = number(limits["low"])
        high = number(limits["high"]) if limits["high"] is not None else None
        if high is not None and high < low:
            raise ValueError("usage bounds must have an ordered lower and upper endpoint")
        normalized[key] = dict(low=low, high=high)
    return normalized


def measurement(value):
    versioned(value)
    if not value["scope"] or not value["source"]:
        raise ValueError("measurements require billing scope and source")
    coverage = value.get("coverage", "partial")
    if coverage not in {"partial", "complete"}:
        raise ValueError("invalid measurement coverage")
    output = dict(kind="measured", scope=value["scope"], workload=value.get("workload"),
                  coverage=coverage, usage=metrics(value["usage"]), source=value["source"])
    if "usage_bounds" in value:
        output["usage_bounds"] = usage_bounds(value["usage_bounds"], output["usage"])
    if "window" in value:
        output["window"] = utc_window(value["window"])
    if "cost" in value:
        output["pricing"] = dict(currency=currency_code(value["cost"]["currency"]),
                                 modeled_total=number(value["cost"]["value"]), stale=[])
    if "output_sha256" in value:
        output["output_sha256"] = output_hashes(value["output_sha256"])
    if "workload_sha256" in value:
        output["workload_sha256"] = workload_digest(value["workload_sha256"])
    return output


def forecast(series, profiles=None, as_of=None):
    with localcontext() as context:
        context.prec = 64
        return _forecast(versioned(series), profiles, as_of)


def rounded_billing_meters(profiles, accounts, billable):
    meters = set()
    for key in billable:
        account, _, meter = key.partition("/")
        profile = profiles.get(accounts.get(account), {})
        rate = profile.get("meters", {}).get(meter, {})
        if "billing_increment" in rate:
            meters.add(key)
    return meters


def projection_amount(current, rate, days):
    if isinstance(rate, Fraction):
        return Fraction(current) + rate * days
    return current + rate * days


def priced_quantity(amount):
    # Every supported billing block boundary is representable at 30 decimal places.
    # An upward conversion preserves its correct side even for repeating rates.
    return decimal_bound(amount, upper=True) if isinstance(amount, Fraction) else amount.quantize(FORECAST_QUANTUM)


def exact_billing_rates(observations, start):
    points = observations[-8:]
    if len(points) < 8:
        points = [(start, None, ZERO), *points]
    recent = [(Fraction(amount) - Fraction(prior)) / (day - previous).days
              for (previous, _, prior), (day, _, amount) in zip(points, points[1:])]
    current_day, _, current = points[-1]
    lifetime = Fraction(current) / (current_day - start).days
    return dict(low=min(lifetime, *recent), expected=median(recent), high=max(lifetime, *recent))


def _forecast(series, profiles, as_of):
    start = calendar_date(series["start"])
    end = calendar_date(series["end"])
    if end <= start or not series["source"] or not series["scope"]:
        raise ValueError("forecast requires an ordered cycle, scope and measurement source")
    weekday = series.get("weekday", False)
    if type(weekday) is not bool:
        raise ValueError("weekday forecast option must be a boolean")
    aligned_replay = series.get("aligned_replay", False)
    if type(aligned_replay) is not bool:
        raise ValueError("aligned replay option must be a boolean")
    points = series["points"]
    if not points or len(points) > 366:
        raise ValueError("forecast requires 1–366 dated snapshots")
    history = defaultdict(list)
    previous = start
    cutoff = start
    provisional_count = 0
    replay_dates = []
    for point in points:
        through = calendar_date(point["through"])
        if not previous < through <= end:
            raise ValueError("snapshot dates must increase within the cycle")
        previous = through
        complete = point.get("complete", True)
        if type(complete) is not bool:
            raise ValueError("snapshot completeness must be a boolean")
        if aligned_replay:
            replay_dates.append(through)
        if not complete:
            provisional_count += 1
            continue
        cutoff = through
        for key, item in metrics(point["usage"]).items():
            if item["value"] is not None:
                history[key].append((through, item["unit"], item["value"]))
    if cutoff == start:
        raise ValueError("forecast needs at least one complete snapshot")
    headroom_at = None
    if "headroom_at" in series:
        headroom_at = calendar_date(series["headroom_at"])
        if not cutoff <= headroom_at <= end:
            raise ValueError("headroom date must be within the unreported part of the cycle")
    headroom_cost = series.get("headroom_cost", False)
    if type(headroom_cost) is not bool:
        raise ValueError("cost headroom option must be a boolean")
    if headroom_cost and headroom_at is None:
        raise ValueError("cost headroom requires a headroom date")
    meter_results = {}
    projected = {label: {} for label in ("low", "expected", "high")}
    limits = metrics(series.get("limits", {}))
    keys, rounded, forecast_rates = {}, set(), {}
    if profiles is not None and "accounts" in series:
        keys = series["billable_meters"]
        if not isinstance(keys, dict) or not keys:
            raise ValueError("expected billable meters mapped to units")
        rounded = rounded_billing_meters(profiles, series["accounts"], keys)
    for key in sorted(set(history) | set(limits)):
        observations = history[key]
        limit = limits.get(key)
        if not observations or observations[-1][0] != cutoff:
            meter_results[key] = missing_at_cutoff(observations, limit, cutoff)
            continue
        latest, unit, current = observations[-1]
        if any(item[1] != unit for item in observations) or (limit and limit["unit"] != unit):
            raise ValueError("units changed in cumulative observations")
        intervals = []
        prior_day, prior_total = start, ZERO
        for day, _, amount in observations:
            if amount < prior_total:
                raise ValueError("cumulative usage fell; use a single cycle and consistent source")
            elapsed = (day - prior_day).days
            intervals.append((elapsed, (amount - prior_total) / elapsed))
            prior_day, prior_total = day, amount
        lifetime = current / (latest - start).days
        observed_rates = [rate for _, rate in intervals[-7:]]
        expected = median(observed_rates)
        rates = dict(low=min(lifetime, *observed_rates), expected=expected, high=max(lifetime, *observed_rates))
        forecast_rates[key] = exact_billing_rates(observations, start) if key in rounded else rates
        for label, rate in forecast_rates[key].items():
            value = projection_amount(current, rate, (end - cutoff).days)
            projected[label][key] = dict(unit=unit, value=priced_quantity(value))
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
    if keys:
        priced_on = pricing_date(as_of)
        price_cache = {}

        def forecast_quote(usage):
            meters = {key: usage.get(key, {"value": None, "unit": unit}) for key, unit in keys.items()}
            if any(meters[key]["unit"] != unit for key, unit in keys.items()):
                raise ValueError("forecast meter unit differs from billing scope")
            # Units are already fixed by the declared billing scope.
            signature = tuple(item["value"].as_tuple() if item["value"] is not None else None for item in meters.values())
            if signature in price_cache:
                from copy import deepcopy

                return deepcopy(price_cache[signature])
            result = quote(profiles, series["accounts"], meters, series["currency"], priced_on)
            price_cache[signature] = result
            return result

        bills = {label: forecast_quote(usage) for label, usage in projected.items()}
        if "budget" in series:
            cap = number(series["budget"])
            budget = {"limit": cap, "days_to_limit": {}, "status": {}}
            crossings = {}
            for label, bill in bills.items():
                result = None
                status = "unknown"
                if bill["modeled_total"] is not None and not bill["stale"] and series.get("coverage") == "complete":
                    status = "beyond_cycle"
                    if bill["modeled_total"] >= cap:
                        status = "reaches_limit"
                        rates = tuple(forecast_rates[key][label] for key in keys)
                        if rates not in crossings:
                            crossings[rates] = days_to_budget(series, profiles, priced_on, keys, meter_results,
                                                              rates, cap, (end - cutoff).days)
                        result = crossings[rates]
                budget["days_to_limit"][label] = result
                budget["status"][label] = status
    result = dict(version=1, kind="projected", scope=series["scope"], source=series["source"],
                  cycle=dict(start=start, end=end, complete_through=cutoff,
                             unreported_days=max(0, (calendar_date(as_of) - cutoff).days) if as_of else None),
                  meters=meter_results, projected=projected, pricing=bills, budget=budget)
    if provisional_count:
        result["cycle"]["provisional_points"] = provisional_count
        result["cycle"]["latest_report_through"] = previous
    if "events" in series:
        usage, windows = project_events(series["events"], meter_results, projected["expected"],
                                        cutoff, end, forecast_rates)
        price = None
        if bills:
            price = forecast_quote(usage)
        result["conditional"] = dict(kind="projected", events=windows, usage=usage, pricing=price)
    if headroom_at is not None:
        headroom = allowance_headroom(meter_results, limits, cutoff, headroom_at, forecast_rates)
        result["headroom"] = headroom
        cycle_event = result.get("conditional")
        if cycle_event is not None:
            days = headroom["lag_days"]
            known = {key: dict(unit=meter["unit"], value=priced_quantity(
                         projection_amount(meter["current"], forecast_rates[key]["expected"], days)))
                     for key, meter in meter_results.items() if meter.get("current") is not None}
            usage, applied = apply_event_rates(cycle_event["events"], meter_results, known,
                                               cutoff, headroom_at, forecast_rates)
            headroom["conditional"] = dict(kind="projected", events=applied, usage=usage)
        if headroom_cost:
            headroom["cost"] = budget_headroom(series, profiles, priced_on if bills else None, result, forecast_rates)
    if weekday:
        from .seasonal import weekday_projection

        result["weekday"] = weekday_projection(history, meter_results, start, cutoff, end)
    if aligned_replay:
        result["aligned_replay"] = aligned_usage_replay(
            series, keys, history, replay_dates, cutoff, end, bills, forecast_quote if keys else None)
    return result


def aligned_usage_replay(series, keys, history, dates, cutoff, end, bills, forecast_quote):
    report = dict(kind="historical-rate-scenarios", status="requires-complete-pricing-scope",
                  windows=[], modeled_range=None)
    if not keys or series.get("coverage") != "complete":
        return report
    if any(key not in history or history[key][-1][0] != cutoff for key in keys):
        return dict(report, status="requires-complete-cutoff")
    if bills["expected"]["stale"] or bills["expected"]["modeled_total"] is None:
        return dict(report, status="requires-current-pricing")
    if cutoff == end:
        return dict(report, status="cycle-complete")

    recent_dates = [day for day in dates if day <= cutoff][-8:]
    values = {key: {day: value for day, _, value in history[key][-8:]} for key in keys}
    pairs = [(start, stop) for start, stop in zip(recent_dates, recent_dates[1:])
             if all(start in meter and stop in meter for meter in values.values())]
    if len(pairs) < 2:
        return dict(report, status="insufficient-aligned-windows")

    remaining = (end - cutoff).days
    for start, stop in pairs:
        scale = Fraction(remaining, (stop - start).days)
        usage = {}
        for key, unit in keys.items():
            meter = values[key]
            increment = Fraction(meter[stop]) - Fraction(meter[start])
            total = Fraction(meter[cutoff]) + increment * scale
            usage[key] = dict(unit=unit, value=priced_quantity(total))
        amount = forecast_quote(usage)["modeled_total"]
        report["windows"].append(dict(start=start, end=stop, modeled_total=amount))
    totals = [window["modeled_total"] for window in report["windows"]]
    return dict(report, status="modeled", modeled_range=dict(low=min(totals), high=max(totals)))


def allowance_headroom(meters, limits, cutoff, through, forecast_rates):
    lag = (through - cutoff).days
    rows = {}
    for name, limit in sorted(limits.items()):
        meter = meters[name]
        current, cap = meter.get("current"), limit["value"]
        cases = None
        if current is not None:
            cases = {}
            for label, rate in forecast_rates[name].items():
                estimated = projection_amount(current, rate, lag)
                if isinstance(estimated, Fraction):
                    estimated = priced_quantity(estimated)
                remaining = None if cap is None else cap - estimated
                cases[label] = dict(estimated_usage=estimated,
                                    remaining=None if remaining is None else max(ZERO, remaining),
                                    excess=None if remaining is None else max(ZERO, -remaining))
        rows[name] = dict(unit=limit["unit"], limit=cap, reported_usage=current,
                          reported_remaining=meter.get("remaining"), cases=cases)
    return dict(kind="projected", through=through, complete_through=cutoff, lag_days=lag,
                rate_model="ordinary", meters=rows)


def headroom_cost_case(total, cap, blocker=None):
    gap = None if total is None or cap is None else cap - total
    return dict(total=total, remaining=None if gap is None else max(ZERO, gap),
                excess=None if gap is None else max(ZERO, -gap), blockers=[blocker] if blocker else [])


def budget_headroom(series, profiles, priced_on, report, forecast_rates):
    cap = number(series["budget"]) if "budget" in series else None
    currency = series.get("currency")
    keys = series.get("billable_meters", {})
    headroom = report["headroom"]
    event = headroom.get("conditional")
    bills, meters, projected = report["pricing"], report["meters"], report["projected"]
    if not bills:
        blocker = "pricing-unavailable"
    elif series.get("coverage") != "complete":
        blocker = "incomplete-coverage"
    elif any(bill["stale"] for bill in bills.values()):
        blocker = "stale-pricing"
    elif any(meters.get(key, {}).get("current") is None for key in keys):
        blocker = "unknown-charges"
    else:
        blocker = None
    labels = ("reported", "low", "expected", "high")
    if event is not None:
        labels += ("conditional",)
    totals = dict.fromkeys(labels)
    if not blocker:
        quotes = {tuple(projected[label][key]["value"] for key in keys): bill for label, bill in bills.items()}
        cycle_event = report.get("conditional")
        if cycle_event is not None and cycle_event["pricing"] is not None:
            quotes[tuple(cycle_event["usage"][key]["value"] for key in keys)] = cycle_event["pricing"]
        days = headroom["lag_days"]
        for label in labels:
            if label == "conditional":
                amounts = tuple(event["usage"][key]["value"] for key in keys)
            else:
                amounts = tuple(priced_quantity(projection_amount(meters[key]["current"],
                    forecast_rates[key].get(label, forecast_rates[key]["expected"] * 0), days)) for key in keys)
            if amounts not in quotes:
                usage = {key: dict(value=value, unit=keys[key]) for key, value in zip(keys, amounts, strict=True)}
                quotes[amounts] = quote(profiles, series["accounts"], usage, currency, priced_on)
            totals[label] = quotes[amounts]["modeled_total"]
    outcomes = {label: headroom_cost_case(total, cap, (blocker or "unknown-charges") if total is None else None)
                for label, total in totals.items()}
    reported = outcomes.pop("reported")
    conditional = outcomes.pop("conditional", None)
    result = dict(kind="projected", currency=currency, limit=cap, at_reported_usage=reported, cases=outcomes)
    if conditional is not None:
        result["conditional"] = conditional
    return result


def missing_at_cutoff(observations, limit, cutoff):
    result = dict(status="missing at latest complete snapshot")
    if not observations:
        return result
    day, unit, amount = observations[-1]
    if any(item[1] != unit for item in observations) or (limit and limit["unit"] != unit):
        result["history_warning"] = "unit-inconsistency"
    elif any(before[2] > after[2] for before, after in zip(observations, observations[1:])):
        result["history_warning"] = "decreasing-counter"
    else:
        result["last_observed"] = dict(through=day, unit=unit, value=amount, age_days=(cutoff - day).days)
    return result


def days_to_budget(series, profiles, as_of, units, meters, rates, cap, days):
    lo, hi = 0, days
    while lo < hi:
        middle = (lo + hi) // 2
        usage = {key: dict(unit=unit, value=priced_quantity(projection_amount(meters[key]["current"], rate, middle)))
                 for (key, unit), rate in zip(units.items(), rates)}
        bill = quote(profiles, series["accounts"], usage, series["currency"], as_of)
        if bill["modeled_total"] >= cap:
            hi = middle
        else:
            lo = middle + 1
    return lo


def project_events(events, meters, expected, cutoff, end, forecast_rates):
    """Replace expected daily increments for bounded future windows."""
    if not isinstance(events, list) or not 1 <= len(events) <= 20:
        raise ValueError("conditional forecast requires 1–20 events")
    by_meter = defaultdict(list)
    for item in events:
        start, until = calendar_date(item["start"]), calendar_date(item["end"])
        key = item["meter"]
        if not cutoff <= start < until <= end:
            raise ValueError("event window must be unobserved and within the cycle")
        if key not in expected or item["unit"] != expected[key]["unit"]:
            raise ValueError("event must match a meter and unit with a current projection")
        if not isinstance(item["source"], str) or not item["source"].strip():
            raise ValueError("event requires an independent source description")
        by_meter[key].append(dict(meter=key, unit=item["unit"], start=start, end=until,
                                  rate_per_day=number(item["rate_per_day"]), source=item["source"]))
    windows = []
    for key in sorted(by_meter):
        previous = cutoff
        for window in sorted(by_meter[key], key=lambda item: item["start"]):
            start, until = window["start"], window["end"]
            if start < previous:
                raise ValueError("event windows for a meter must not overlap")
            previous = until
            windows.append(window)
    return apply_event_rates(windows, meters, expected, cutoff, end, forecast_rates)


def apply_event_rates(windows, meters, expected, cutoff, through, forecast_rates):
    amounts, applied = {}, []
    for window in windows:
        start, stop = window["start"], min(window["end"], through)
        if start >= stop:
            continue
        key = window["meter"]
        meter = meters[key]
        daily = forecast_rates[key]["expected"]
        if key not in amounts:
            amounts[key] = projection_amount(meter["current"], daily, (through - cutoff).days)
        event_rate = Fraction(window["rate_per_day"]) if isinstance(daily, Fraction) else window["rate_per_day"]
        amounts[key] += (event_rate - daily) * (stop - start).days
        applied.append(dict(window, end=stop))
    usage = dict(expected)
    for key, amount in amounts.items():
        usage[key] = dict(unit=meters[key]["unit"], value=priced_quantity(amount))
    return usage, applied
