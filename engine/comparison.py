"""Compare projected architecture costs over matched demand and billing scope."""

from decimal import localcontext

from .cost import pricing_date
from .data import number, versioned
from .model import EVIDENCE, simulate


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
                unknown=list(pricing["unknown"]), stale=list(pricing["stale"]), accounts={
                    key: dict(profile=account["profile"], fixed=account["fixed"],
                              credit_applied=account["credit_applied"])
                    for key, account in pricing["accounts"].items()
                })


def metered(side):
    pricing = side["pricing"]
    return {f"{account}/{meter}": (dict(item, cost=None) if account in pricing["stale"] else item)
            for account, row in pricing["accounts"].items() for meter, item in row["meters"].items()}


def shared_context(baseline, candidate, document):
    from .measurement import metrics

    versioned(document)
    if document["scope"] != baseline["scope"] or document["evidence"] not in EVIDENCE or not document["source"]:
        raise ValueError("shared usage requires matching scope and an evidence source")
    usage = metrics(document["usage"])
    if not 1 <= len(usage) <= 100:
        raise ValueError("shared usage requires 1–100 meters")
    for key in usage:
        account, sep, _ = key.partition("/")
        profile = baseline["accounts"].get(account)
        if not sep or profile is None or candidate["accounts"].get(account) != profile:
            raise ValueError("shared usage must reference the same billing account and profile in both variants")
    return dict(scope=document["scope"], evidence=document["evidence"], source=document["source"], usage=usage)


def compare_workloads(baseline, candidate, profiles, demand, as_of=None, *, shared_usage=None,
                      conditional_delta=False):
    """A delta is candidate minus baseline. Inventory completeness is declared by the caller."""
    keys = (demand,) if isinstance(demand, str) else tuple(demand)
    if not keys or len(keys) != len(set(keys)) or any(not isinstance(key, str) or not key for key in keys):
        raise ValueError("supply distinct workload demand metrics")
    for field in ("scope", "workload", "currency"):
        if not baseline.get(field) or baseline[field] != candidate.get(field):
            raise ValueError("comparison needs matching scope, workload and currency")
    if baseline.get("scenarios", {}).keys() != candidate.get("scenarios", {}).keys():
        raise ValueError("comparison needs the same named scenarios")
    shared = shared_context(baseline, candidate, shared_usage) if shared_usage is not None else None
    background = shared["usage"] if shared else None
    local_meters = None
    if conditional_delta and baseline["accounts"] == candidate["accounts"]:
        local_meters = tuple(set(document.get("required_meters", {})) |
                             {term["meter"] for term in document["terms"]}
                             for document in (baseline, candidate))
    as_of = pricing_date(as_of)
    baseline_scenarios = baseline.get("scenarios", {})
    constant_baseline = bool(baseline_scenarios) and all(
        isinstance(changes, dict) and not changes for changes in baseline_scenarios.values())
    before = simulate(dict(baseline, scenarios={}) if constant_baseline else baseline,
                      profiles, as_of, sensitivity=False, billing_background=background)["scenarios"]
    after = simulate(candidate, profiles, as_of, sensitivity=False, billing_background=background)["scenarios"]
    comparisons = {}
    with localcontext() as context:
        context.prec = 40
        for name in ("expected", *baseline_scenarios):
            original = before["expected" if constant_baseline else name]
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
            comparisons[name] = dict(demand={key: dict(item) for key, item in matched.items()},
                                     delta=delta, direction=direction,
                                     baseline=baseline_bill, candidate=candidate_bill, meters=meters)
            if conditional_delta:
                bound = None
                if delta is None and local_meters is not None:
                    from .shared_delta import conditional_bill_delta

                    bound = conditional_bill_delta(original, changed, profiles, background or {}, local_meters)
                comparisons[name]["conditional_delta"] = bound
    result = dict(version=1, kind="projected", scope=baseline["scope"], workload=baseline["workload"],
                  currency=baseline["currency"], as_of=as_of.isoformat(), scenarios=comparisons)
    if shared is not None:
        result["shared_usage"] = shared
    return result


def sweep_workloads(baseline, candidate, profiles, demand, variable, values, as_of=None, *, shared_usage=None,
                    conditional_delta=False, apply_to="candidate"):
    """Locate sampled crossings and ties without assuming monotonic bills."""
    if apply_to not in ("candidate", "both"):
        raise ValueError("sweep apply_to must be candidate or both")
    if baseline.get("scenarios") or candidate.get("scenarios"):
        raise ValueError("use models with default assumptions only for a sweep")
    if variable not in candidate.get("variables", {}):
        raise ValueError("sweep variable is not declared by the candidate")
    if apply_to == "both" and variable not in baseline.get("variables", {}):
        raise ValueError("shared sweep variable must be declared by both workloads")
    if not isinstance(values, (list, tuple)) or not 2 <= len(values) <= 20:
        raise ValueError("sweep requires 2–20 points")
    values = list(map(number, values))
    if any(left >= right for left, right in zip(values, values[1:])):
        raise ValueError("sweep points must increase strictly")
    first = "expected" if apply_to == "both" else "sweep-0"
    labels = {first: values[0]}
    labels.update((f"sweep-{index}", value) for index, value in enumerate(values[1:], 1))
    changes = {name: {variable: value} for name, value in labels.items() if name != "expected"}
    before = {name: {} for name in changes}
    if apply_to == "both":
        def align_default(model):
            variables = dict(model["variables"])
            variables[variable] = dict(variables[variable], value=values[0])
            return dict(model, variables=variables)

        baseline, candidate = align_default(baseline), align_default(candidate)
        before = changes
    comparison = compare_workloads(dict(baseline, scenarios=before), dict(candidate, scenarios=changes),
                                   profiles, demand, as_of, shared_usage=shared_usage,
                                   conditional_delta=conditional_delta)
    scenarios = comparison.pop("scenarios")
    points = [dict(value=value, delta=row["delta"], direction=row["direction"],
                   baseline=row["baseline"]["total"], candidate=row["candidate"]["total"],
                   blockers=sorted(set(row["baseline"]["blockers"]) | set(row["candidate"]["blockers"])))
              for name, value in labels.items() for row in (scenarios[name],)]
    if conditional_delta:
        for point, name in zip(points, labels, strict=True):
            point["conditional_delta"] = scenarios[name]["conditional_delta"]
    ties = [point["value"] for point in points if point["delta"] == 0]
    brackets = [[left["value"], right["value"]]
                for left, right in zip(points, points[1:])
                if None not in (left["delta"], right["delta"]) and
                ((left["delta"] < 0 < right["delta"]) or (right["delta"] < 0 < left["delta"]))]
    if apply_to == "both":
        comparison["apply_to"] = apply_to
    return dict(comparison, variable=variable, points=points, brackets=brackets, ties=ties)
