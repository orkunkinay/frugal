"""Evaluate declarative financial constraints and comparable baselines."""

from datetime import date
from decimal import localcontext

from .data import ZERO, calendar_date, identifier, number, versioned

REGRESSION_OPERATORS = {"max_growth_percent", "max_increase"}


def value_of(sample, key, unit):
    if key == "cost":
        price = sample.get("pricing", {})
        if sample["coverage"] != "complete" or price.get("stale") or price.get("currency") != unit:
            return None
        value = price.get("modeled_total")
    else:
        item = sample["usage"].get(key, {})
        if item.get("unit") != unit:
            return None
        value = item.get("value")
    return None if value is None else number(value)


def read_metric(sample, rule):
    value = value_of(sample, rule["metric"], rule["unit"])
    if value is None or "per" not in rule:
        return value
    per = rule["per"]
    count = value_of(sample, per["metric"], per["unit"])
    return value / count if count else None


def match_workload(metrics, candidate, baseline):
    if not isinstance(metrics, dict) or not 1 <= len(metrics) <= 16:
        raise ValueError("match requires 1–16 workload metrics mapped to their units")
    matches = {}
    for key, unit in metrics.items():
        if not isinstance(key, str) or not key or key == "cost" or not isinstance(unit, str) or not unit:
            raise ValueError("match requires workload counters with units")
        observed = value_of(candidate, key, unit)
        before = value_of(baseline, key, unit) if baseline is not None else None
        status = "unknown" if None in (before, observed) else "matched" if before == observed else "different"
        matches[key] = dict(unit=unit, baseline=before, observed=observed, status=status)
    return matches


def check(policy, candidate, baseline=None, as_of=None):
    with localcontext() as context:
        context.prec = 48
        return _check(versioned(policy), candidate, baseline, as_of)


def _check(policy, candidate, baseline, as_of):
    today = calendar_date(as_of) if as_of else date.today()
    if candidate["kind"] not in {"measured", "projected"} or candidate["scope"] != policy["scope"]:
        raise ValueError("policy scope must match candidate scope")
    if "workload" in policy and candidate.get("workload") != policy["workload"]:
        raise ValueError("policy workload must match candidate workload")
    if baseline and (baseline["kind"], baseline["scope"], baseline.get("workload")) != (
            candidate["kind"], candidate["scope"], candidate.get("workload")):
        raise ValueError("baseline and candidate must share evidence kind, scope, and workload")
    constraints = policy["constraints"]
    if not constraints:
        raise ValueError("policy requires at least one constraint")
    ids = [identifier(rule["id"]) for rule in constraints]
    if len(ids) != len(set(ids)):
        raise ValueError("policy constraint IDs must be unique")
    exceptions = policy.get("exceptions", {})
    if set(exceptions) - set(ids):
        raise ValueError("unknown constraint in policy exception")
    for exception in exceptions.values():
        if not exception["reason"].strip() or not exception["approval"].strip():
            raise ValueError("policy exception needs a reason and approval reference")
        calendar_date(exception["expires"])
        number(exception["bound"], signed=True)

    matches = None
    match_failure = None
    if "match" in policy:
        if not any(rule["op"] in REGRESSION_OPERATORS for rule in constraints):
            raise ValueError("workload match requires a regression constraint")
        matches = match_workload(policy["match"], candidate, baseline)
        statuses = {item["status"] for item in matches.values()}
        if "different" in statuses:
            match_failure = "unmatched-workload"
        elif "unknown" in statuses:
            match_failure = "unknown-workload"

    checks = []
    for rule, rule_id in zip(constraints, ids):
        op = rule["op"]
        if op not in {"max", "min"} | REGRESSION_OPERATORS:
            raise ValueError("unknown policy operator")
        threshold = number(rule["limit"])
        if "reserve" in rule:
            reserve = number(rule["reserve"])
            if op != "max" or reserve > threshold:
                raise ValueError("reserve requires a max and must fit within it")
            threshold -= reserve
        value = read_metric(candidate, rule)
        before = None
        if op in REGRESSION_OPERATORS:
            if not candidate.get("workload"):
                raise ValueError("regression checks require a comparable workload id")
            before = read_metric(baseline, rule) if baseline is not None else None
            if match_failure or before is None or value is None:
                result = None
            elif op == "max_increase":
                result = value - before
            elif before:
                result = (value - before) * 100 / before
            else:
                # Any positive growth from zero breaches a relative guardrail.
                result = ZERO if value == ZERO else None
        else:
            result = value
        if op in REGRESSION_OPERATORS and match_failure:
            status = match_failure
        elif result is None:
            status = "unknown"
            if op == "max_growth_percent" and before == ZERO and value is not None:
                status = "growth-from-zero"
        else:
            status = "pass" if (result >= threshold if op == "min" else result <= threshold) else "violation"
        exception = exceptions.get(rule_id)
        approval = None
        if status == "violation" and exception and today <= calendar_date(exception["expires"]):
            bound = number(exception["bound"], signed=True)
            if (result >= bound if op == "min" else result <= bound):
                status = "exception"
                approval = exception["approval"]
        checks.append(dict(id=rule_id, metric=rule["metric"], observed=value, baseline=before,
                           result=result, limit=threshold, status=status, approval=approval))
    outcome = dict(version=1, kind=candidate["kind"], scope=candidate["scope"], checks=checks,
                   pass_=all(item["status"] in {"pass", "exception"} for item in checks))
    if matches is not None:
        outcome["match"] = matches
    return outcome


def frontier(document):
    versioned(document)
    objectives = document["objectives"]
    if not objectives or any(direction not in {"min", "max"} for direction in objectives.values()):
        raise ValueError("objectives require min/max directions")
    eligible = {}
    excluded = {}
    for name, row in document["alternatives"].items():
        violated = []
        for metric, limit in document.get("limits", {}).items():
            value = row.get(metric)
            if not limit or set(limit) - {"min", "max"}:
                raise ValueError("frontier limits require min or max")
            if value is None or any(number(value) < number(bound) if op == "min" else number(value) > number(bound)
                                    for op, bound in limit.items()):
                violated.append(metric)
        if violated or any(row.get(metric) is None for metric in objectives):
            excluded[name] = sorted(set(violated) | {metric for metric in objectives if row.get(metric) is None})
        else:
            eligible[name] = tuple(number(row[metric]) * (-1 if direction == "max" else 1)
                                   for metric, direction in objectives.items())
    return dict(version=1, efficient=sorted(
        name for name, vector in eligible.items() if not any(
            other != vector and all(a <= b for a, b in zip(other, vector))
            for other in eligible.values()
        )
    ), excluded=excluded, feasible=sorted(eligible))
