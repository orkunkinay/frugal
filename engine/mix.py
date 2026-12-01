"""Split observed resource rates into workload mix and within-class changes."""

from decimal import Decimal, localcontext
from fractions import Fraction

from .data import identifier, number, utc_window, versioned

PER_REQUESTS = 1000
MAX_CLASSES = 64


def counts(row):
    if not isinstance(row, dict) or set(row) != {"requests", "usage"}:
        raise ValueError("traffic readings require requests and usage")
    requests = row["requests"]
    if requests is not None:
        requests = number(requests)
        if requests != requests.to_integral_value():
            raise ValueError("traffic request counts must be whole numbers")
        requests = int(requests)
    usage = None if row["usage"] is None else Fraction(number(row["usage"]))
    return requests, usage


def sample(raw, side):
    required = {"scope", "classification", "unit", "window", "coverage", "totals", "classes"}
    if not isinstance(raw, dict) or set(raw) != required or raw["coverage"] not in ("complete", "partial"):
        raise ValueError("expected a scoped traffic breakdown with coverage, totals and classes")
    scope = {key: identifier(raw[key]) for key in ("scope", "classification", "unit")}
    window = utc_window(raw["window"])
    rows = raw["classes"]
    if not isinstance(rows, dict) or not 1 <= len(rows) <= MAX_CLASSES:
        raise ValueError("workload breakdown requires 1–64 named classes")
    rows = {identifier(name): counts(row) for name, row in rows.items()}
    totals = counts(raw["totals"])
    errors = []
    if raw["coverage"] == "partial":
        errors.append("partial-coverage")
    if None in totals:
        errors.append("missing-totals")
    elif totals[0] == 0:
        errors.append("no-requests")
    if any(requests is None for requests, _ in rows.values()):
        errors.append("missing-class-requests")
    if any(usage is None for _, usage in rows.values()):
        errors.append("missing-class-usage")
    if any(requests == 0 and usage for requests, usage in rows.values()):
        errors.append("usage-without-requests")
    if not errors and totals != (sum(requests for requests, _ in rows.values()),
                                 sum((usage for _, usage in rows.values()), Fraction())):
        errors.append("totals-do-not-reconcile")
    active = {name: values for name, values in rows.items() if values[0]}
    return dict(scope, window=window, classes=active, totals=totals,
                blockers=[f"{side}-{error}" for error in errors])


def displayed(amount):
    with localcontext() as context:
        context.prec = 64
        value = (Decimal(amount.numerator) / amount.denominator).quantize(Decimal("1e-12"))
    return dict(value=value, exact=str(amount))


def decompose_traffic_mix(document):
    """Apply the symmetric two-factor rate decomposition to an exhaustive partition."""
    versioned(document)
    if set(document) != {"version", "baseline", "candidate"}:
        raise ValueError("provide baseline and candidate traffic breakdowns")
    baseline, candidate = (sample(document[side], side) for side in ("baseline", "candidate"))
    blockers = baseline["blockers"] + candidate["blockers"]
    for key in ("scope", "classification", "unit"):
        if baseline[key] != candidate[key]:
            blockers.append("different-" + key)
    left, right = baseline["window"], candidate["window"]
    if left != right and max(left["start"], right["start"]) < min(left["end"], right["end"]):
        blockers.append("overlapping-windows")
    if not blockers and baseline["classes"].keys() != candidate["classes"].keys():
        blockers.append("different-active-classes")
    result = dict(version=1, kind="observability", per_requests=PER_REQUESTS, baseline_window=left,
                  candidate_window=right)
    if blockers:
        return dict(result, status="unknown", blockers=blockers)

    request_before, usage_before = baseline["totals"]
    request_after, usage_after = candidate["totals"]
    gross_before = usage_before * PER_REQUESTS / request_before
    gross_after = usage_after * PER_REQUESTS / request_after
    mix_total = within_total = Fraction()
    classes = []
    for name in sorted(baseline["classes"]):
        before_count, before_usage = baseline["classes"][name]
        after_count, after_usage = candidate["classes"][name]
        before_share = Fraction(before_count, request_before)
        after_share = Fraction(after_count, request_after)
        before_rate = before_usage * PER_REQUESTS / before_count
        after_rate = after_usage * PER_REQUESTS / after_count
        mix = (after_share - before_share) * (before_rate + after_rate) / 2
        within = (after_rate - before_rate) * (before_share + after_share) / 2
        mix_total += mix
        within_total += within
        classes.append(dict(id=name, mix=displayed(mix), within_class=displayed(within)))
    return dict(result, status="comparable", scope=baseline["scope"], classification=baseline["classification"],
                unit=baseline["unit"], baseline_rate=displayed(gross_before), candidate_rate=displayed(gross_after),
                components=dict(overall=displayed(gross_after - gross_before), mix=displayed(mix_total),
                                within_class=displayed(within_total)), classes=classes)
