"""Evaluate declarative financial constraints and comparable baselines."""

from datetime import date
from decimal import Context, localcontext
from fractions import Fraction

from .data import (
    ZERO, calendar_date, decimal_bound, identifier, number, output_hashes, utc_window, versioned, window_seconds,
    workload_digest,
)

REGRESSION_OPERATORS = {"max_growth_percent", "max_increase"}


def uses_cost(policy):
    return any(rule["metric"] == "cost" or rule.get("per", {}).get("metric") == "cost"
               for rule in policy["constraints"])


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


def metric_values(sample, rule):
    value = value_of(sample, rule["metric"], rule["unit"])
    if value is None or "per" not in rule:
        return value, value
    per = rule["per"]
    count = value_of(sample, per["metric"], per["unit"])
    return (value / count, Fraction(value) / Fraction(count)) if count else (None, None)


def metric_interval(sample, metric, unit):
    exact = value_of(sample, metric, unit)
    if exact is not None:
        return dict(low=exact, high=exact)
    if metric == "cost" or sample["usage"].get(metric, {}).get("unit") != unit:
        return None
    return sample.get("usage_bounds", {}).get(metric)


def metric_bounds(sample, rule):
    numerator = metric_interval(sample, rule["metric"], rule["unit"])
    if numerator is None or "per" not in rule:
        return numerator
    denominator = metric_interval(sample, rule["per"]["metric"], rule["per"]["unit"])
    if denominator is None or not denominator["low"]:
        return None
    lowest = Fraction(0) if denominator["high"] is None else Fraction(numerator["low"]) / Fraction(denominator["high"])
    highest = None if numerator["high"] is None else Fraction(numerator["high"]) / Fraction(denominator["low"])
    return dict(low=lowest, high=highest)


def regression_change(value, before, op):
    if op == "max_increase":
        return value - before
    if before:
        return (value - before) * 100 / before
    # A positive increase from zero has no percentage value.
    return ZERO if value == ZERO else None


def constraint_outcome(value, threshold, op, exception):
    if (value >= threshold if op == "min" else value <= threshold):
        return "pass", None
    if exception is not None:
        bound = number(exception["bound"], signed=True)
        if (value >= bound if op == "min" else value <= bound):
            return "exception", exception["approval"]
    return "violation", None


def bounded_outcome(bounds, threshold, op, exception):
    """Apply the same monotone policy to the best and worst feasible values."""
    low, high = bounds["low"], bounds["high"]
    worst, best = (low, high) if op == "min" else (high, low)
    if worst is not None:
        status, approval = constraint_outcome(worst, threshold, op, exception)
        if status != "violation":
            return status, approval
    if best is not None and constraint_outcome(best, threshold, op, exception)[0] == "violation":
        return "violation", None
    return "unknown", None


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


def match_workload_partition(specification, candidate, baseline):
    if not isinstance(specification, dict) or set(specification) != {"total", "classes", "unit"}:
        raise ValueError("partition matching requires a total, classes and unit")
    total, classes, unit = (specification[key] for key in ("total", "classes", "unit"))
    if (not isinstance(classes, list) or not 1 <= len(classes) <= 15
            or any(not isinstance(key, str) or not key for key in (total, *classes))
            or len({total, *classes}) != len(classes) + 1):
        raise ValueError("partition matching requires a total and 1–15 distinct workload classes")
    readings = match_workload(dict.fromkeys((total, *classes), unit), candidate, baseline)

    def coverage(side):
        values = [item[side] for item in readings.values()]
        if None in values:
            return "unknown"
        if any(value != value.to_integral_value() for value in values):
            return "inconsistent"
        return "reconciled" if int(values[0]) == sum(map(int, values[1:])) else "inconsistent"

    left, right = coverage("baseline"), coverage("observed")
    if "inconsistent" in (left, right):
        status = "inconsistent"
    elif "unknown" in (left, right):
        status = "unknown"
    else:
        status = "matched" if all(item["status"] == "matched" for item in readings.values()) else "different"
    return dict(status=status, baseline_coverage=left, candidate_coverage=right, total=total, meters=readings)


def match_observation_windows(mode, candidate, baseline):
    if mode not in {"exact", "duration"} or candidate["kind"] != "measured":
        raise ValueError("window matching requires measured exact or duration comparisons")
    before = utc_window(baseline["window"]) if baseline and "window" in baseline else None
    after = utc_window(candidate["window"]) if "window" in candidate else None
    before_seconds = window_seconds(before) if before else None
    after_seconds = window_seconds(after) if after else None
    status = "unknown"
    if before and after:
        equivalent = before == after if mode == "exact" else before_seconds == after_seconds
        status = "matched" if equivalent else "different"
    return dict(mode=mode, status=status, baseline=before, candidate=after,
                baseline_seconds=before_seconds, candidate_seconds=after_seconds)


def match_outputs(names, candidate, baseline):
    if candidate["kind"] != "measured" or not candidate.get("workload"):
        raise ValueError("output matching requires measured samples and a comparable workload id")
    if not isinstance(names, list) or not 1 <= len(names) <= 16:
        raise ValueError("select 1–16 output fingerprints to match")
    keys = [identifier(name) for name in names]
    if len(set(keys)) != len(keys):
        raise ValueError("output match names must be distinct")
    before = output_hashes(baseline.get("output_sha256", {})) if baseline is not None else {}
    after = output_hashes(candidate.get("output_sha256", {}))
    matches = {}
    for key in keys:
        left, right = before.get(key), after.get(key)
        matches[key] = "unknown" if None in (left, right) else "matched" if left == right else "different"
    return matches


def check(policy, candidate, baseline=None, as_of=None):
    with localcontext(Context(prec=48)):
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
    require_digest = policy.get("match_workload_digest", False)
    if type(require_digest) is not bool:
        raise ValueError("match_workload_digest must be a boolean")
    digest_match = None
    if require_digest:
        if candidate["kind"] != "measured" or not candidate.get("workload"):
            raise ValueError("workload digest matching requires measured samples and a comparable workload id")
        before_digest = workload_digest(baseline.get("workload_sha256")) if baseline is not None else None
        after_digest = workload_digest(candidate.get("workload_sha256"))
        if before_digest is None or after_digest is None:
            digest_match = "unknown"
        else:
            digest_match = "matched" if before_digest == after_digest else "different"
    outputs = match_outputs(policy["match_outputs"], candidate, baseline) if "match_outputs" in policy else None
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
    window_match = None
    partition_match = None
    if (require_digest or "match" in policy or "match_window" in policy) and not any(
            rule["op"] in REGRESSION_OPERATORS for rule in constraints):
        raise ValueError("matching evidence requires a regression constraint")
    if "match" in policy:
        matches = match_workload(policy["match"], candidate, baseline)
        statuses = {item["status"] for item in matches.values()}
        if "different" in statuses:
            match_failure = "unmatched-workload"
        elif "unknown" in statuses:
            match_failure = "unknown-workload"
    if "match_partition" in policy:
        if candidate["kind"] != "measured" or not any(rule["op"] in REGRESSION_OPERATORS for rule in constraints):
            raise ValueError("partition matching requires measured regression checks")
        partition_match = match_workload_partition(policy["match_partition"], candidate, baseline)
        match_failure = match_failure or {"different": "unmatched-workload-partition",
                                          "unknown": "unknown-workload-partition",
                                          "inconsistent": "invalid-workload-partition"}.get(partition_match["status"])
    if "match_window" in policy:
        window_match = match_observation_windows(policy["match_window"], candidate, baseline)
        match_failure = {"different": "window-mismatch", "unknown": "unknown-window"}.get(window_match["status"], match_failure)
    if digest_match is not None:
        match_failure = match_failure or {"different": "unmatched-workload-digest",
                                          "unknown": "unknown-workload-digest"}.get(digest_match)

    checks = []
    for rule, rule_id in zip(constraints, ids):
        op = rule["op"]
        if op not in {"max", "min"} | REGRESSION_OPERATORS:
            raise ValueError("unknown policy operator")
        allow_bounded = rule.get("allow_bounded", False)
        if type(allow_bounded) is not bool:
            raise ValueError("allow_bounded must be a boolean")
        if allow_bounded and (candidate["kind"] != "measured" or op not in {"max", "min"} or rule["metric"] == "cost"):
            raise ValueError("bounded evidence requires an absolute measured usage rule")
        threshold = number(rule["limit"])
        exact_threshold = threshold
        if "reserve" in rule:
            reserve = number(rule["reserve"])
            if op != "max" or reserve > threshold:
                raise ValueError("reserve requires a max and must fit within it")
            exact_threshold = Fraction(threshold) - Fraction(reserve)
            threshold -= reserve
        value, exact_value = metric_values(candidate, rule)
        before = None
        if op in REGRESSION_OPERATORS:
            if not candidate.get("workload"):
                raise ValueError("regression checks require a comparable workload id")
            before, exact_before = metric_values(baseline, rule) if baseline is not None else (None, None)
            if match_failure or before is None or value is None:
                result = exact_result = None
            else:
                result = regression_change(value, before, op)
                exact_result = regression_change(Fraction(exact_value), Fraction(exact_before), op)
        else:
            result = value
            exact_result = exact_value
        exception = exceptions.get(rule_id)
        if exception and today > calendar_date(exception["expires"]):
            exception = None
        approval = None
        bounds = None
        if op in REGRESSION_OPERATORS and match_failure:
            status = match_failure
        elif exact_result is not None:
            status, approval = constraint_outcome(exact_result, exact_threshold, op, exception)
        else:
            status = "growth-from-zero" if op == "max_growth_percent" and before == ZERO and value is not None else "unknown"
            if allow_bounded:
                bounds = metric_bounds(candidate, rule)
                if bounds is not None:
                    status, approval = bounded_outcome(bounds, exact_threshold, op, exception)
        reading = dict(id=rule_id, metric=rule["metric"], observed=value, baseline=before,
                       result=result, limit=threshold, status=status, approval=approval)
        if bounds is not None:
            reading["bounds"] = {edge: decimal_bound(value, upper=edge == "high") if isinstance(value, Fraction) else value
                                 for edge, value in bounds.items()}
        checks.append(reading)
    outcome = dict(version=1, kind=candidate["kind"], scope=candidate["scope"], checks=checks,
                   pass_=all(item["status"] in {"pass", "exception"} for item in checks))
    if matches is not None:
        outcome["match"] = matches
    if partition_match is not None:
        outcome["partition_match"] = partition_match
    if window_match is not None:
        outcome["window_match"] = window_match
    if digest_match is not None:
        outcome["workload_digest_match"] = digest_match
    if outputs is not None:
        outcome["output_match"] = outputs
        outcome["pass_"] &= all(status == "matched" for status in outputs.values())
    return outcome


def frontier(document):
    versioned(document)
    mode = document.get("mode", "points")
    if mode not in {"points", "intervals", "paired-scenarios"}:
        raise ValueError("unknown frontier mode")
    objectives = document["objectives"]
    if not objectives or any(direction not in {"min", "max"} for direction in objectives.values()):
        raise ValueError("objectives require min/max directions")
    regret_metric = document.get("regret_metric")
    sensitivity = document.get("regret_sensitivity", False)
    if type(sensitivity) is not bool:
        raise ValueError("regret sensitivity must be boolean")
    if sensitivity and regret_metric is None:
        raise ValueError("regret sensitivity requires a regret metric")
    if "regret_metric" in document:
        if mode != "paired-scenarios":
            raise ValueError("regret requires paired scenarios")
        if not isinstance(regret_metric, str) or regret_metric not in objectives:
            raise ValueError("regret metric must name a declared objective")
        regret_direction = objectives[regret_metric]
    alternatives = document["alternatives"]
    use_intervals = mode == "intervals"
    report_uncertainty = mode != "points"
    if report_uncertainty and (len(alternatives) > 200 or len(objectives) > 16):
        raise ValueError("bounded frontiers support up to 200 alternatives and 16 objectives")
    rules = document.get("limits", {})
    if mode == "paired-scenarios":
        objectives, rules, alternatives = pair_scenarios(document, objectives, rules, alternatives)
    limits = {}
    for metric, rule in rules.items():
        if not rule or set(rule) - {"min", "max"}:
            raise ValueError("frontier limits require min or max")
        minimum, maximum = (number(rule[key]) if key in rule else None for key in ("min", "max"))
        if report_uncertainty and minimum is not None and maximum is not None and minimum > maximum:
            raise ValueError("frontier limits are contradictory")
        limits[metric] = (minimum, maximum)

    eligible, excluded, uncertain = {}, {}, {}
    for name, row in alternatives.items():
        bounds = {metric: interval_value(row[metric], use_intervals) for metric in objectives.keys() | limits.keys()
                  if row.get(metric) is not None}
        violated = set(objectives) - bounds.keys()
        unresolved = set()
        for metric, (minimum, maximum) in limits.items():
            if metric not in bounds:
                (unresolved if report_uncertainty else violated).add(metric)
                continue
            low, high = bounds[metric]
            if (minimum is not None and high < minimum) or (maximum is not None and low > maximum):
                violated.add(metric)
            elif (minimum is not None and low < minimum) or (maximum is not None and high > maximum):
                unresolved.add(metric)
        if violated:
            excluded[name] = sorted(violated)
        elif unresolved:
            uncertain[name] = sorted(unresolved)
        else:
            eligible[name] = tuple(bounds[metric] if direction == "min" else negate_interval(bounds[metric])
                                   for metric, direction in objectives.items())
    if sensitivity:
        efficient, sole_dependents = single_dominator_frontier(eligible)
    else:
        efficient = sorted(name for name, vector in eligible.items()
                           if not any(dominates(other, vector) for other in eligible.values()))
    result = dict(version=1, efficient=efficient, excluded=excluded, feasible=sorted(eligible))
    if report_uncertainty:
        result["uncertain"] = uncertain
    if regret_metric is not None:
        positions = {key: index for index, key in enumerate(objectives)}
        columns = {case: positions[f"{case}/{regret_metric}"] for case in document["scenarios"]}
        regret = scenario_regret(regret_metric, regret_direction, columns, eligible, efficient)
        if sensitivity:
            regret["sensitivity"] = regret_dependence(regret, columns, eligible, efficient, sole_dependents)
        result["regret"] = regret
    return result


def single_dominator_frontier(eligible):
    efficient, sole_dependents = [], {}
    for name, vector in eligible.items():
        dominators = (other for other, values in eligible.items() if dominates(values, vector))
        first = next(dominators, None)
        if first is None:
            efficient.append(name)
        elif next(dominators, None) is None:
            # Removing one alternative can expose only options it alone dominates.
            sole_dependents.setdefault(first, set()).add(name)
    return sorted(efficient), sole_dependents


def lowest_scores(scores):
    minimum = min(scores.values(), default=None)
    return sorted(name for name, score in scores.items() if score == minimum)


def scenario_regret(metric, direction, columns, eligible, efficient):
    report = dict(metric=metric, direction=direction, reference={}, alternatives={}, winners=[])
    if not eligible:
        return report
    by_option = {name: {} for name in eligible}
    with localcontext(Context(prec=64)):
        for case, position in columns.items():
            # Paired objective vectors are already oriented toward smaller values.
            values = {name: vector[position][0] for name, vector in eligible.items()}
            best = min(values.values())
            report["reference"][case] = dict(value=best if direction == "min" else best.copy_negate(),
                                              alternatives=sorted(name for name, value in values.items() if value == best))
            for name, value in values.items():
                by_option[name][case] = value - best
    report["alternatives"] = {name: dict(worst=max(cases.values()), by_scenario=cases)
                              for name, cases in by_option.items()}
    report["winners"] = lowest_scores({name: report["alternatives"][name]["worst"] for name in efficient})
    return report


def regret_dependence(regret, columns, eligible, efficient, sole_dependents):
    by_scenario = {}
    for omitted in columns:
        scores = {name: max(value for case, value in regret["alternatives"][name]["by_scenario"].items()
                            if case != omitted) for name in efficient}
        by_scenario[omitted] = lowest_scores(scores)
    by_reference = {}
    references = {row["alternatives"][0] for row in regret["reference"].values() if len(row["alternatives"]) == 1}
    for omitted in sorted(references):
        remaining = {name: vector for name, vector in eligible.items() if name != omitted}
        choices = (set(efficient) - {omitted}) | sole_dependents.get(omitted, set())
        report = scenario_regret(regret["metric"], regret["direction"], columns, remaining, choices)
        by_reference[omitted] = report["winners"]
    return dict(scenarios_without=by_scenario, reference_options_without=by_reference)


def pair_scenarios(document, objectives, limits, alternatives):
    scenarios = document["scenarios"]
    if not isinstance(scenarios, list) or not 2 <= len(scenarios) <= 12:
        raise ValueError("paired frontiers require 2–12 scenarios")
    scenarios = [identifier(name) for name in scenarios]
    if len(set(scenarios)) != len(scenarios):
        raise ValueError("paired scenario names must be unique")
    metrics = objectives.keys() | limits.keys()
    if len(metrics) * len(scenarios) > 128:
        raise ValueError("paired frontier supports at most 128 scenario metrics")
    match = document.get("match", [])
    if not isinstance(match, list) or len(match) > 16 or any(not isinstance(key, str) or not key for key in match):
        raise ValueError("paired match requires up to 16 demand metrics")
    expected_cases = set(scenarios)
    common_demand = {}
    expanded = {}
    for name, cases in alternatives.items():
        if set(cases) != expected_cases:
            raise ValueError("each alternative requires the same named scenarios")
        for scenario in scenarios:
            values = cases[scenario]
            demand = tuple(number(values[key]) if values.get(key) is not None else None for key in match)
            if None in demand or common_demand.setdefault(scenario, demand) != demand:
                raise ValueError("paired demand differs or is unavailable")
        expanded[name] = {f"{scenario}/{metric}": cases[scenario].get(metric)
                          for scenario in scenarios for metric in metrics}
    return ({f"{scenario}/{metric}": direction for scenario in scenarios for metric, direction in objectives.items()},
            {f"{scenario}/{metric}": rule for scenario in scenarios for metric, rule in limits.items()}, expanded)


def interval_value(value, use_intervals):
    if not use_intervals or not isinstance(value, dict):
        point = number(value)
        return point, point
    if set(value) != {"low", "high"}:
        raise ValueError("frontier intervals require low and high")
    low, high = number(value["low"]), number(value["high"])
    if low > high:
        raise ValueError("frontier interval bounds are reversed")
    return low, high


def negate_interval(bounds):
    low, high = bounds
    return high.copy_negate(), low.copy_negate()


def dominates(left, right):
    better = False
    for (_, worst), (best, _) in zip(left, right):
        if worst > best:
            return False
        better = better or worst < best
    return better
