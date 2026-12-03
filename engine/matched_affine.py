"""Derive exact demand ranges from narrowly supported workload equations."""

import ast
from decimal import localcontext
from fractions import Fraction

from .affine_crossover import compare_meter_demand, validate_range
from .comparison import shared_context
from .data import number, versioned
from .interaction_intervals import interval
from .joint_affine import compare_joint_meter_demand
from .model import add_billing_background, expression, simulate


def demand_degree(node, variable):
    if isinstance(node, ast.Name):
        return int(node.id == variable)
    if isinstance(node, ast.Constant):
        return 0
    left = demand_degree(node.left, variable)
    right = demand_degree(node.right, variable)
    if left is None or right is None:
        return None
    if isinstance(node.op, ast.Mult):
        return left + right if left + right <= 1 else None
    if isinstance(node.op, ast.Div):
        return None if right else left
    return max(left, right)


def exact_endpoints(document, variable, first, last):
    variables = dict(document.get("variables", {}))
    if variable not in variables or document.get("scenarios"):
        raise ValueError("exact sweeps require a declared variable and default-only workloads")
    variables[variable] = dict(variables[variable], value=first)
    domain = {}
    for name, item in variables.items():
        if item["value"] is None:
            domain[name] = None
            continue
        value = number(item["value"])
        domain[name] = Fraction(value), Fraction(value), max(0, -value.as_tuple().exponent)
    domain[variable] = Fraction(first), Fraction(last), 0

    def verify(text):
        def check(node):
            if demand_degree(node, variable) is None or interval(node, text, domain) is None:
                raise ValueError("exact demand requires linear expressions with known values and exact decimals")

        expression(text, variables, on_syntax=check)

    terms = document["terms"]
    for field in (*terms, *document.get("metrics", {}).values()):
        verify(field["expression"])
    metered = set(document.get("required_meters", {})) | {term["meter"] for term in terms}
    projected = simulate(dict(document, variables=variables, scenarios={"upper": {variable: last}}),
                         None, sensitivity=False)["scenarios"]
    return projected["expected"]["usage"], projected["upper"]["usage"], metered


def demand_unit(keys, baseline, candidate, first, last):
    unit = None
    for key in keys:
        low, high = (usage.get(key) for usage in baseline[:2])
        if (not low or not high or low["value"] is None or high["value"] is None
                or (low, high) != tuple(usage.get(key) for usage in candidate[:2])):
            raise ValueError("demand differs or is unavailable in an exact sweep")
        if unit is None and (low["value"], high["value"]) == (first, last):
            unit = low["unit"]
    if unit is None:
        raise ValueError("an exact sweep needs a matched demand metric equal to the sweep variable")
    return unit


def demand_arm(document, endpoints, shared, first, last, *, joint):
    low, high, metered = endpoints
    varying = {key for key in metered if low[key]["value"] != high[key]["value"]}
    if joint and len(varying) > 16:
        raise ValueError("joint demand supports up to 16 varying meters per workload")
    if not joint and len(varying) != 1:
        raise ValueError("exact demand requires one varying meter per workload")
    fixed = {key: low[key] for key in metered - varying}
    background = dict(shared)
    targets = {}
    for meter in sorted(varying):
        unit, lower = low[meter]["unit"], Fraction(low[meter]["value"])
        slope = (Fraction(high[meter]["value"]) - lower) / (last - first)
        offset = lower - slope * first
        if meter in background:
            usage = background.pop(meter)
            if usage["unit"] != unit:
                raise ValueError("shared usage unit differs from the modeled meter")
            if usage["value"] is None:
                raise ValueError("shared usage on the varying meter must be known")
            offset += Fraction(usage["value"])
        targets[meter] = dict(unit=unit, offset=offset, per_demand=slope)
    with localcontext() as context:
        context.prec = 64
        add_billing_background(fixed, background)
    arm = dict(coverage=document.get("coverage", "partial"), accounts=document["accounts"], fixed_usage=fixed)
    if joint:
        arm["variable_meters"] = targets
    else:
        meter, target = next(iter(targets.items()))
        arm["variable_meter"] = dict(target, meter=meter)
    return arm


def exact_sweep_workloads(baseline, candidate, profiles, demand, variable, first, last, as_of=None, *, shared_usage=None,
                          joint=False, rounding_segments=None):
    validate_range(first, last)
    if type(joint) is not bool:
        raise ValueError("set joint to true or false for an exact sweep")
    if joint and rounding_segments is not None:
        raise ValueError("rounded refinement requires one varying meter per workload")
    if first == last:
        raise ValueError("exact workload sweep requires distinct whole-demand endpoints")
    keys = (demand,) if isinstance(demand, str) else tuple(demand)
    if not keys or any(not isinstance(key, str) or not key for key in keys) or len(keys) != len(set(keys)):
        raise ValueError("supply distinct workload demand metrics")
    for field in ("scope", "workload", "currency"):
        if not baseline.get(field) or baseline[field] != candidate.get(field):
            raise ValueError("comparison needs matching scope, workload and currency")
    shared = shared_context(baseline, candidate, shared_usage)["usage"] if shared_usage is not None else {}
    before = exact_endpoints(versioned(baseline), variable, first, last)
    after = exact_endpoints(versioned(candidate), variable, first, last)
    unit = demand_unit(keys, before, after, first, last)
    document = dict(version=1, scope=baseline["scope"], currency=baseline["currency"],
                    demand=dict(unit=unit, first=first, last=last),
                    baseline=demand_arm(baseline, before, shared, first, last, joint=joint),
                    candidate=demand_arm(candidate, after, shared, first, last, joint=joint))
    result = (compare_joint_meter_demand(document, profiles, as_of) if joint else
              compare_meter_demand(document, profiles, as_of, rounding_segments=rounding_segments))
    return dict(result, variable=variable)
