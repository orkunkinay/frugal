"""Constrained pricing for reviewed whole-unit meter partitions."""

from collections import defaultdict
from fractions import Fraction

from .cost import marginal_tiers
from .data import ZERO, number


def linear_charge_bounds(buckets, total):
    """Allocate a feasible residual total to the cheapest and dearest capacity first."""
    left = total - sum(low for low, _, _ in buckets)
    offered = sorted((rate, high - low) for low, high, rate in buckets)
    if not 0 <= left <= sum(room for _, room in offered):
        raise ValueError("usage buckets cannot account for the supplied total")
    mandatory = sum((low * rate for low, _, rate in buckets), Fraction(0))

    def charge(order):
        remaining, cost = left, mandatory
        for rate, room in order:
            take = min(remaining, room)
            cost += take * rate
            remaining -= take
            if not remaining:
                break
        return cost

    return charge(offered), charge(reversed(offered))


def whole(value):
    if value != value.to_integral_value():
        raise ValueError("usage partitions require whole quantities and limits")
    return int(value)


def reviewed_partitions(raw, accounts, usage, limits):
    if not isinstance(raw, list) or not 1 <= len(raw) <= 32:
        raise ValueError("provide 1–32 reviewed usage partitions")
    partitions = []
    visited = set()
    for group in raw:
        if not isinstance(group, dict) or set(group) != {"total", "meters"}:
            raise ValueError("each partition requires one total and a list of meters")
        total, keys = whole(number(group["total"])), group["meters"]
        if not isinstance(keys, list) or not 2 <= len(keys) <= 64:
            raise ValueError("each partition requires 2–64 distinct meters")
        members = []
        account_units = set()
        for key in keys:
            if not isinstance(key, str) or key not in usage or key in visited:
                raise ValueError("partition meters must be declared and may occur once")
            visited.add(key)
            alias, separator, meter = key.partition("/")
            if not separator or alias not in accounts:
                raise ValueError("partition meters must reference a declared billing account")
            item = usage[key]
            account_units.add((alias, item["unit"]))
            value = item["value"]
            bounds = limits.get(key, dict(low=ZERO if value is None else value, high=value))
            low = whole(bounds["low"])
            high = total if bounds["high"] is None else min(total, whole(bounds["high"]))
            members.append((key, meter, low, high))
        if len(account_units) != 1:
            raise ValueError("partition meters must share an account and unit")
        alias, unit = account_units.pop()
        if not sum(low for _, _, low, _ in members) <= total <= sum(high for _, _, _, high in members):
            raise ValueError("partition meter quantities cannot equal the reviewed total")
        partitions.append((alias, unit, total, members))
    return partitions


def linear_rate(rate, unit):
    if rate is None:
        return None
    if rate["unit"] != unit:
        raise ValueError("usage unit does not match price book unit")
    tiers = rate.get("tiers")
    if "billing_increment" in rate or number(rate.get("included", 0)) or not isinstance(tiers, list) or len(tiers) != 1:
        return None
    up_to, price, per = next(marginal_tiers(tiers))
    if up_to is None:
        return Fraction(price) / Fraction(per), bool(rate.get("credit_eligible", False))
    return None


def priced_partitions(partitions, profiles, accounts):
    covered = set()
    charges = defaultdict(list)
    for alias, unit, total, members in partitions:
        rates = profiles[accounts[alias]]["meters"]
        terms = [linear_rate(rates.get(meter), unit) for _, meter, _, _ in members]
        if None in terms or len({eligible for _, eligible in terms}) != 1:
            continue
        lower, upper = linear_charge_bounds(
            [(low, high, rate) for (_, _, low, high), (rate, _) in zip(members, terms, strict=True)], total)
        charges[alias].append((lower, upper, terms[0][1]))
        covered.update(key for key, _, _, _ in members)
    return covered, charges
