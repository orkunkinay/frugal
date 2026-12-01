"""Compare projected architecture costs over matched demand and billing scope."""

from datetime import date
from decimal import localcontext

from .model import simulate


def bill_summary(side):
    pricing = side["pricing"]
    blockers = []
    if side["coverage"] != "complete":
        blockers.append("incomplete-coverage")
    if pricing["unknown"]:
        blockers.append("unknown-charges")
    if pricing["stale"]:
        blockers.append("stale-pricing")
    return dict(total=None if blockers else pricing["modeled_total"], blockers=blockers,
                unknown=pricing["unknown"], stale=pricing["stale"], accounts={
                    key: dict(profile=account["profile"], fixed=account["fixed"],
                              credit_applied=account["credit_applied"])
                    for key, account in pricing["accounts"].items()
                })


def metered(side):
    pricing = side["pricing"]
    return {f"{account}/{meter}": (dict(item, cost=None) if account in pricing["stale"] else item)
            for account, row in pricing["accounts"].items() for meter, item in row["meters"].items()}


def compare_workloads(baseline, candidate, profiles, demand, as_of=None):
    """A delta is candidate minus baseline. Inventory completeness is declared by the caller."""
    keys = (demand,) if isinstance(demand, str) else tuple(demand)
    if not keys or len(keys) != len(set(keys)) or any(not isinstance(key, str) or not key for key in keys):
        raise ValueError("supply distinct workload demand metrics")
    for field in ("scope", "workload", "currency"):
        if not baseline.get(field) or baseline[field] != candidate.get(field):
            raise ValueError("comparison needs matching scope, workload and currency")
    if baseline.get("scenarios", {}).keys() != candidate.get("scenarios", {}).keys():
        raise ValueError("comparison needs the same named scenarios")
    as_of = as_of if as_of is not None else date.today().isoformat()
    before = simulate(baseline, profiles, as_of, sensitivity=False)["scenarios"]
    after = simulate(candidate, profiles, as_of, sensitivity=False)["scenarios"]
    comparisons = {}
    with localcontext() as context:
        context.prec = 40
        for name, original in before.items():
            changed = after[name]
            # Compare demand before prices; different volumes cannot establish an architectural effect.
            matched = {key: original["usage"].get(key) for key in keys}
            if any(not item or item["value"] is None or item != changed["usage"].get(key)
                   for key, item in matched.items()):
                raise ValueError("demand differs or is unavailable in a matched scenario")
            baseline_bill, candidate_bill = bill_summary(original), bill_summary(changed)
            left, right = baseline_bill["total"], candidate_bill["total"]
            delta = None if left is None or right is None else right - left
            direction = "unknown" if delta is None else "same" if not delta else "lower" if delta < 0 else "higher"
            a, b = metered(original), metered(changed)
            meters = {}
            for meter in sorted(a.keys() | b.keys()):
                left_item, right_item = a.get(meter), b.get(meter)
                if left_item and right_item and left_item["unit"] != right_item["unit"]:
                    raise ValueError("a shared meter must keep its unit across the comparison")
                fields = ("unit", "value", "cost")
                meters[meter] = dict(baseline={key: left_item[key] for key in fields} if left_item else None,
                                     candidate={key: right_item[key] for key in fields} if right_item else None)
            comparisons[name] = dict(demand=matched, delta=delta, direction=direction,
                                     baseline=baseline_bill, candidate=candidate_bill, meters=meters)
    return dict(version=1, kind="projected", scope=baseline["scope"], workload=baseline["workload"],
                currency=baseline["currency"], as_of=as_of, scenarios=comparisons)
