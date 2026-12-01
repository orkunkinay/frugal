"""Optional weekday estimates qualified against a held-out week."""

from datetime import timedelta
from statistics import median

from .data import ZERO


def daily_tail(observations, start):
    daily = []
    previous, total = start, ZERO
    for day, _, value in observations:
        if (day - previous).days == 1:
            daily.append((previous.weekday(), value - total))
        else:
            daily.clear()
        previous, total = day, value
    return daily[-28:]


def weekday_rates(daily):
    return [median([amount for day, amount in daily if day == weekday]) for weekday in range(7)]


def latest_comparison(daily, cutoff):
    weekday, actual = daily[-1]
    earlier = [amount for day, amount in daily[:-1] if day == weekday]
    expected = median(earlier)
    spread = median([abs(amount - expected) for amount in earlier])
    return dict(period_start=cutoff - timedelta(days=1), actual=actual, expected=expected,
                comparable_days=len(earlier), upward_anomaly=actual > expected + max(4 * spread, expected / 2))


def weekday_projection(history, meters, start, cutoff, end):
    estimates, diagnostics = {}, {}
    for key, meter in meters.items():
        if "current" not in meter:
            diagnostics[key] = dict(status="current-meter-unavailable")
            continue
        daily = daily_tail(history[key], start)
        detail = diagnostics[key] = dict(status="insufficient-history", daily_samples=len(daily))
        if len(daily) < 21:
            continue

        training, validation = daily[:-7], daily[-7:]
        weekday = weekday_rates(training)
        ordinary = median([amount for _, amount in training[-7:]])
        ordinary_error = sum((abs(amount - ordinary) for _, amount in validation), ZERO)
        weekday_error = sum((abs(amount - weekday[day]) for day, amount in validation), ZERO)
        detail.update(status="not-improved", holdout=dict(days=7, ordinary_error=ordinary_error,
                                                           weekday_error=weekday_error))
        if ordinary_error == ZERO or 5 * weekday_error > 4 * ordinary_error:
            continue

        detail["status"] = "qualified"
        detail["latest_comparison"] = latest_comparison(daily, cutoff)
        forecast_rates = weekday_rates(daily)
        weeks, remaining = divmod((end - cutoff).days, 7)
        upcoming = sum(forecast_rates, ZERO) * weeks
        upcoming += sum((forecast_rates[(cutoff.weekday() + index) % 7] for index in range(remaining)), ZERO)
        estimates[key] = dict(unit=meter["unit"], value=meter["current"] + upcoming)

    return dict(kind="projected", meters=diagnostics, usage=estimates)
