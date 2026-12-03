"""Assess published capacity tiers without inferring provider billing transitions."""

from .cost import pricing_date
from .data import ZERO, calendar_date, identifier, number, versioned

METERS = ("requests", "transfer_gb")


def usage_interval(value, meter):
    if value is None:
        return ZERO, None
    if isinstance(value, dict):
        if set(value) != {"low", "high"}:
            raise ValueError("capacity bounds require low and high")
        low = number(value["low"])
        high = None if value["high"] is None else number(value["high"])
        if high is not None and high < low:
            raise ValueError("capacity bounds must be ordered")
    else:
        low = high = number(value)
    if meter == "requests" and any(point is not None and point != point.to_integral_value() for point in (low, high)):
        raise ValueError("CDN request counts must be whole numbers")
    return low, high


def tier_fit(tier, intervals):
    if any(low > tier[meter] for meter, (low, _) in intervals.items()):
        return "exceeds"
    if all(high is not None and high <= tier[meter] for meter, (_, high) in intervals.items()):
        return "fits"
    return "uncertain"


def assess_capacity(document, tariff, as_of=None):
    """Return conditional capacity fit and published add-ons for one account workload."""
    versioned(document)
    required = {"version", "scope", "eligibility", "usage"}
    if not required <= document.keys() <= required | {"current_tier"}:
        raise ValueError("CDN capacity assessment requires a scope, eligibility and usage")
    scope = identifier(document["scope"])
    eligibility = document["eligibility"]
    if eligibility not in ("confirmed", "unknown", "excluded"):
        raise ValueError("Flat Rate CDN eligibility must be confirmed, unknown or excluded")
    usage = document["usage"]
    if not isinstance(usage, dict) or set(usage) != set(METERS):
        raise ValueError("supply CDN requests and transfer in GB, using null when unavailable")
    intervals = {meter: usage_interval(usage[meter], meter) for meter in METERS}
    versioned(tariff)
    retrieved = calendar_date(tariff["retrieved"])
    fresh = 0 <= (pricing_date(as_of) - retrieved).days <= tariff["valid_days"]
    tiers = []
    for tier in tariff["tiers"]:
        row = dict(tier, fit=tier_fit(tier, intervals))
        if not fresh:
            row["monthly_addon_usd"] = None
        tiers.append(row)
    fits = {row["id"]: row["fit"] for row in tiers}
    current = document.get("current_tier")
    if current is not None and (not isinstance(current, str) or current not in fits):
        raise ValueError("current tier must name a published Flat Rate CDN tier")
    first_possible = next((name for name, fit in fits.items() if fit != "exceeds"), None)
    first_certain = next((name for name, fit in fits.items() if fit == "fits"), None)
    return dict(version=1, kind="simulation", scope=scope, eligibility=eligibility,
                usage={meter: dict(low=low, high=high) for meter, (low, high) in intervals.items()},
                fresh=fresh, tariff_revision=tariff["revision"], retrieved=retrieved, source=tariff["source"],
                tiers=tiers, current_tier=current, current_fit=fits.get(current),
                first_possible_tier=first_possible, first_certain_tier=first_certain,
                possible_outside_tiers=first_certain is None, provider_transition=None)
