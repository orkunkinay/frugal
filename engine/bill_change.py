"""Attribute modeled changes in a bill to measured usage and reviewed tariffs."""

from datetime import timedelta
from decimal import localcontext

from .cost import quote
from .data import calendar_date, currency_code, identifier, utc_timestamp, versioned
from .measurement import measurement


def bill_sample(raw):
    if raw.get("kind") != "measured" or "window" not in raw:
        raise ValueError("bill change requires dated measured billing-cycle usage")
    sample = measurement(raw)
    if not 1 <= len(sample["usage"]) <= 256:
        raise ValueError("bill change requires 1–256 billed meters per cycle")
    accounts = raw["accounts"]
    if not isinstance(accounts, dict) or not 1 <= len(accounts) <= 32:
        raise ValueError("bill change requires 1–32 billing account aliases")
    sample["accounts"] = {identifier(alias): identifier(profile) for alias, profile in accounts.items()}
    sample["price_at"] = calendar_date(raw["price_at"])
    return sample


def pricing_day_in_cycle(sample):
    start = utc_timestamp(sample["window"]["start"]).date()
    last = (utc_timestamp(sample["window"]["end"]) - timedelta(seconds=1)).date()
    return start <= sample["price_at"] <= last


def comparable_meter_scope(before, after):
    first, second = before["usage"], after["usage"]
    if before["coverage"] != "complete" or after["coverage"] != "complete":
        return "incomplete-coverage"
    if first.keys() != second.keys():
        return "different-meters"
    if any(first[key]["unit"] != second[key]["unit"] for key in first):
        return "different-units"
    if any(entry["value"] is None for usage in (first, second) for entry in usage.values()):
        return "missing-usage"
    if not pricing_day_in_cycle(before) or not pricing_day_in_cycle(after):
        return "tariff-date-outside-cycle"
    return None


def attribute_bill_change(document, profiles):
    """Apply both observed quantity sets to both historical tariff sets."""
    versioned(document)
    currency = currency_code(document["currency"])
    before, after = (bill_sample(document[side]) for side in ("baseline", "candidate"))
    result = dict(version=1, kind="projected", status="unknown", currency=currency, blockers=[],
                  baseline_window=before["window"], candidate_window=after["window"])
    for condition, reason in (
        (before["scope"] != after["scope"], "different-scope"),
        (before["accounts"].keys() != after["accounts"].keys(), "different-accounts"),
        (before["window"]["end"] > after["window"]["start"], "nonsequential-cycles"),
    ):
        if condition:
            return dict(result, blockers=[reason])
    result["scope"] = before["scope"]

    with localcontext() as context:
        # Differences of quote decimals can span the full supported price scale.
        context.prec = 256
        return attribute_comparable_cycles(result, profiles, before, after)


def attribute_comparable_cycles(result, profiles, before, after):
    currency = result["currency"]
    observed = [sample.get("pricing") for sample in (before, after)]
    if all(observed):
        if any(invoice["currency"] != currency for invoice in observed):
            result["invoice_blocker"] = "different-invoice-currency"
        else:
            first, last = (invoice["modeled_total"] for invoice in observed)
            result["invoice"] = dict(baseline=first, candidate=last, delta=last - first, unexplained=None)

    blocker = comparable_meter_scope(before, after)
    if blocker:
        return dict(result, blockers=[blocker])
    snapshots = [profiles.get(name) for sample in (before, after) for name in sample["accounts"].values()]
    if any(profile is None for profile in snapshots):
        return dict(result, blockers=["missing-tariff-profile"])
    if any(profile["currency"] != currency for profile in snapshots):
        return dict(result, blockers=["different-tariff-currency"])

    bills = {}
    for label, usage, tariff in (
        ("previous", before, before),
        ("candidate_usage", after, before),
        ("candidate_tariff", before, after),
        ("current", after, after),
    ):
        bills[label] = quote(profiles, tariff["accounts"], usage["usage"], currency, tariff["price_at"])
    if any(bill["stale"] for bill in bills.values()):
        return dict(result, blockers=["stale-pricing"])
    if any(bill["modeled_total"] is None for bill in bills.values()):
        return dict(result, blockers=["unpriced-quote"])

    totals = {label: bill["modeled_total"] for label, bill in bills.items()}
    old_bill, changed_usage, changed_tariff, new_bill = totals.values()
    delta = new_bill - old_bill
    usage_old_tariff = changed_usage - old_bill
    usage_new_tariff = new_bill - changed_tariff
    usage = (usage_old_tariff + usage_new_tariff) / 2
    components = dict(delta=delta, usage=usage, tariff=delta - usage,
                      interaction=usage_new_tariff - usage_old_tariff)
    if "invoice" in result:
        result["invoice"]["unexplained"] = result["invoice"]["delta"] - delta
    tariff_context = {label: {"price_at": sample["price_at"], "accounts": sample["accounts"]}
                      for label, sample in (("baseline", before), ("candidate", after))}
    return dict(result, status="comparable", quotes=totals, components=components, tariffs=tariff_context)
