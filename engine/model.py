"""Safe application-level equations, scenario simulation and sensitivity."""

import ast
from collections import defaultdict
from decimal import Decimal, DivisionByZero, InvalidOperation, localcontext
import operator

from .cost import pricing_date, quote, usage_by_account
from .data import ZERO, currency_code, identifier, number, versioned

OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
EVIDENCE = {"measured", "inferred", "assumed"}


def expression(text, allowed, *, signed=False, on_syntax=None):
    if not isinstance(text, str) or not 0 < len(text) <= 320:
        raise ValueError("invalid expression length")
    tree = ast.parse(text, mode="eval")
    if sum(1 for _ in ast.walk(tree)) > 75:
        raise ValueError("expression exceeds complexity limit")

    def compile_node(node):
        if isinstance(node, ast.Name) and node.id in allowed:
            return lambda env: env[node.id]
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            literal = number(ast.get_source_segment(text, node))
            return lambda env: literal
        if isinstance(node, ast.BinOp) and type(node.op) in OPS:
            left = compile_node(node.left)
            right = compile_node(node.right)
            operation = OPS[type(node.op)]

            def evaluate(env):
                a, b = left(env), right(env)
                return None if a is None or b is None else operation(a, b)

            return evaluate
        raise ValueError("expressions accept declared variables and decimal arithmetic only")

    compiled = compile_node(tree.body)
    if on_syntax is not None:
        on_syntax(tree.body)

    def evaluate(env):
        try:
            result = compiled(env)
        except (DivisionByZero, InvalidOperation):
            raise ValueError("invalid arithmetic in expression") from None
        if result is not None and (abs(result) > number("1e30") or (result < 0 and not signed)):
            raise ValueError("expression result is outside the supported range")
        # Match the portable JSON input precision after evaluating the entire expression.
        if result is not None and result.as_tuple().exponent < -30:
            return result.quantize(number("1e-30"))
        return result

    return evaluate


def simulate(document, profiles, as_of=None, *, sensitivity=True, billing_background=None):
    """Evaluate a workload. Pass profiles=None for usage and unpriced sensitivity."""
    with localcontext() as context:
        context.prec = 64
        return _simulate(versioned(document), profiles, as_of, sensitivity, billing_background or {})


def simulate_scenario(document, profiles, scenario, as_of=None):
    """Validate the workload and return only the selected scenario for a policy check."""
    with localcontext() as context:
        context.prec = 64
        result = _simulate(versioned(document), profiles, as_of, False, {}, selected=scenario)
        return result["scenarios"][scenario]


def add_billing_background(billable, background):
    for key, item in background.items():
        existing = billable.get(key)
        if existing is None:
            billable[key] = item
            continue
        if existing["unit"] != item["unit"]:
            raise ValueError("shared usage unit differs from the modeled meter")
        left, right = existing["value"], item["value"]
        billable[key] = dict(unit=item["unit"], value=None if left is None or right is None else left + right)


def billing_signature(billable):
    result = {}
    for key, item in billable.items():
        value = item["value"]
        if value is not None and not isinstance(value, Decimal):
            value = number(value)
        result[key] = (item["unit"], None if value is None else value.as_tuple())
    return result


def sensitivity_pairs(raw, variables):
    if not isinstance(raw, list) or len(raw) > 8:
        raise ValueError("choose at most eight sensitivity interaction pairs")
    pairs = {}
    for pair in raw:
        if (not isinstance(pair, list) or len(pair) != 2
                or any(not isinstance(name, str) or name not in variables
                       or variables[name].get("sensitivity") is None for name in pair)
                or pair[0] == pair[1]):
            raise ValueError("each sensitivity interaction needs two distinct bracketed variables")
        ordered = tuple(sorted(pair))
        if ordered in pairs:
            raise ValueError("duplicate sensitivity interaction pair")
        pairs[ordered] = tuple(tuple(map(number, variables[name]["sensitivity"])) for name in ordered)
    return pairs


def mixed_difference(corners):
    low_low, low_high, high_low, high_high = corners
    return None if None in corners else high_high - high_low - low_high + low_low


def repeated_sensitivity_points(pairs, values):
    # Distinct changed-variable sets uniquely identify corners unless a
    # bracket touches the baseline or repeats its two endpoints.
    for names, spans in pairs.items():
        for name, (low, high) in zip(names, spans):
            baseline = values[name]
            endpoints = (low.as_tuple(), high.as_tuple())
            if endpoints[0] == endpoints[1] or (baseline is not None and baseline.as_tuple() in endpoints):
                return True
    return False


def evaluate_point(changes, values, evaluate, reference_quote, points, *, price=True):
    if points is None:
        return evaluate(values | changes, reference_quote, price=price)[0]
    key = tuple((name, change.as_tuple()) for name, change in sorted(changes.items())
                if values[name] is None or values[name].as_tuple() != change.as_tuple())
    if key not in points:
        report, _ = evaluate(values | changes, reference_quote, price=price)
        points[key] = dict(usage=report["usage"], pricing=report["pricing"])
    return points[key]


def paired_effects(pairs, values, evaluate, reference_quote, points, *, price):
    effects = []
    for (left, right), (span_left, span_right) in pairs.items():
        corners = [evaluate_point({left: a, right: b}, values, evaluate, reference_quote, points, price=price)
                   for a in span_left for b in span_right]
        usage = {key: mixed_difference([corner["usage"][key]["value"] for corner in corners])
                 for key in corners[0]["usage"]}
        cost = mixed_difference([corner["pricing"].get("modeled_total") for corner in corners]) if price else None
        effects.append(dict(variables=[left, right], usage_interaction=usage, cost_interaction=cost))
    return effects


def _simulate(document, profiles, as_of, sensitivity, billing_background, *, selected=None):
    variables = document.get("variables", {})
    if len(variables) > 100 or len(document["terms"]) > 200 or len(document.get("scenarios", {})) > 20:
        raise ValueError("workload exceeds model limits")
    values = {}
    for key, item in variables.items():
        identifier(key)
        if item["evidence"] not in EVIDENCE or not item["source"]:
            raise ValueError("each variable requires evidence and a source")
        values[key] = None if item["value"] is None else number(item["value"])
    accounts = document["accounts"]
    if not document["scope"] or not accounts:
        raise ValueError("a workload requires a scope and at least one billing account")
    required = document.get("required_meters", {})
    if not isinstance(required, dict) or any(not isinstance(unit, str) or not unit for unit in required.values()):
        raise ValueError("required meters must map meter IDs to units")
    terms = []
    for term in document["terms"]:
        if not isinstance(term["unit"], str) or not term["unit"] or not term["source"]:
            raise ValueError("each model term requires a unit and a source")
        terms.append((term, expression(term["expression"], values)))
    extra = document.get("metrics", {})
    metrics = {key: expression(item["expression"], values) for key, item in extra.items()}

    def evaluate(environment, shared_quote=None, *, price=True):
        collected = defaultdict(list)
        attribution = []
        for term, calculate in terms:
            result = calculate(environment)
            meter = term["meter"]
            attribution.append(dict(meter=meter, unit=term["unit"], value=result,
                                    expression=term["expression"], source=term["source"]))
            collected[meter].append((term["unit"], result))
        usage = {}
        for key, parts in collected.items():
            units = {unit for unit, _ in parts}
            if len(units) != 1:
                raise ValueError("model terms for the same meter must use the same unit")
            value = None if any(item is None for _, item in parts) else sum((item for _, item in parts), ZERO)
            usage[key] = dict(unit=units.pop(), value=value)
        for key, unit in required.items():
            if key not in usage:
                usage[key] = dict(unit=unit, value=None)
            elif usage[key]["unit"] != unit:
                raise ValueError("required meter unit differs from modeled unit")
        for key, calculate in metrics.items():
            if key in usage or key == "cost" or not extra[key]["unit"]:
                raise ValueError("invalid or duplicate derived metric")
            usage[key] = dict(unit=extra[key]["unit"], value=calculate(environment))
        billable = {key: usage[key] for key in collected.keys() | required.keys()}
        add_billing_background(billable, billing_background)
        if profiles is None or not price:
            usage_by_account(accounts, billable)
            for item in billable.values():
                if item["value"] is not None:
                    number(item["value"])
            bill = {}
        elif shared_quote is not None and billing_signature(billable) == shared_quote[0]:
            bill = shared_quote[1]
        else:
            bill = quote(profiles, accounts, billable, document["currency"], as_of)
        coverage = document.get("coverage", "partial")
        if coverage not in {"complete", "partial"}:
            raise ValueError("coverage must be complete or partial")
        return (dict(kind="projected", scope=document["scope"], coverage=coverage, workload=document.get("workload"),
                     usage=usage, pricing=bill, attribution=attribution), billable)

    scenarios = document.get("scenarios", {})
    if "expected" in scenarios or any(set(changes) - values.keys() for changes in scenarios.values()):
        raise ValueError("scenario references an unknown variable or replaces expected case")
    if selected not in (None, "expected") and selected not in scenarios:
        raise KeyError(selected)
    if profiles is None:
        currency_code(document["currency"])
        for account, profile in accounts.items():
            identifier(account)
            identifier(profile)
    else:
        as_of = pricing_date(as_of)
    expected, reference_billable = evaluate(values, price=selected in (None, "expected"))
    output = {"expected": expected}
    for name, changes in scenarios.items():
        identifier(name)
        output[name], _ = evaluate(values | {key: None if value is None else number(value)
                                             for key, value in changes.items()}, price=selected in (None, name))
    effects = []
    pairs = None
    if sensitivity:
        shared_quote = None
        if "interaction_pairs" in document:
            pairs = sensitivity_pairs(document["interaction_pairs"], variables)
        points = {(): expected} if pairs and repeated_sensitivity_points(pairs, values) else None
        pair_variables = {name for pair in pairs for name in pair} if points is not None else ()
        for name, value in values.items():
            interval = variables[name].get("sensitivity")
            if interval is None:
                continue
            low, high = map(number, interval)
            if high < low or (value is not None and not low <= value <= high):
                raise ValueError("sensitivity endpoints must bracket the central value")
            if profiles is not None and shared_quote is None:
                # Sensitivity uses only the total. Named scenario reports retain independent quotes.
                shared_quote = (billing_signature(reference_billable), expected["pricing"])
            if name in pair_variables:
                cheaper = evaluate_point({name: low}, values, evaluate, shared_quote, points)
                dearer = evaluate_point({name: high}, values, evaluate, shared_quote, points)
            else:
                cheaper, _ = evaluate(values | {name: low}, shared_quote)
                dearer, _ = evaluate(values | {name: high}, shared_quote)
            a, b = (item["pricing"].get("modeled_total") for item in (cheaper, dearer))
            usage_deltas = {}
            for key in expected["usage"]:
                lower = cheaper["usage"][key]["value"]
                upper = dearer["usage"][key]["value"]
                if lower is not None and upper is not None and lower != upper:
                    usage_deltas[key] = upper - lower
            effects.append(dict(variable=name, low=low, high=high, usage_deltas=usage_deltas,
                                cost_delta=None if a is None or b is None else b - a))
        effects.sort(key=lambda item: (item["cost_delta"] is None,
                                       -abs(item["cost_delta"] or ZERO), item["variable"]))
    reported_variables = {name: {key: item[key] for key in ("value", "evidence", "source", "sensitivity")
                                 if key in item} for name, item in variables.items()}
    result = dict(version=1, scenarios=output, variables=reported_variables, sensitivity=effects)
    if pairs is not None:
        price = profiles is not None and expected["coverage"] == "complete" and not expected["pricing"].get("stale")
        result["interactions"] = paired_effects(pairs, values, evaluate, shared_quote, points, price=price)
    return result
