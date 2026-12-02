"""Build matched R2 monthly scenarios through the existing comparison engine."""

from engine.comparison import compare_workloads


SCOPE = "r2-cohort-month"
UNITS = {"storage_gb_month": "GB-month", "class_a": "count", "class_b": "count", "retrieval_gb": "GB"}
METER_UNITS = {f"asset/{storage_class}_{measure}": unit
               for storage_class in ("standard", "infrequent")
               for measure, unit in UNITS.items()}


def workload(storage_class, assumptions, reads):
    observed = {"storage_gb_month": assumptions["storage"], "class_a": assumptions["writes"],
                "class_b": reads, "retrieval_gb": assumptions["retrieval"]}
    quantities = {f"asset/{storage_class}_{meter}": value for meter, value in observed.items()}
    meters = [dict(meter=meter, unit=unit, expression=str(quantities.get(meter, 0)), source="synthetic cohort")
              for meter, unit in METER_UNITS.items()]
    demand = dict(reads=dict(unit="count", expression=str(reads)),
                  writes=dict(unit="count", expression=str(assumptions["writes"])),
                  retrieval=dict(unit="GB", expression=str(assumptions["retrieval"])))
    return dict(version=1, scope=SCOPE, workload="matched-cohort", coverage="complete", currency="USD",
                accounts={"asset": "cloudflare-r2"}, required_meters=METER_UNITS, variables={},
                terms=meters, metrics=demand)


def compare_classes(assumptions, background, profiles, as_of):
    baseline = workload("standard", assumptions, assumptions["reads"])
    candidate = workload("infrequent", assumptions, assumptions.get("candidate_reads", assumptions["reads"]))
    shared = None
    if background:
        usage = {f"asset/{meter}": dict(unit=METER_UNITS[f"asset/{meter}"], value=value)
                 for meter, value in background.items()}
        shared = dict(version=1, scope=SCOPE, evidence="assumed", source="synthetic shared usage", usage=usage)
    return compare_workloads(baseline, candidate, profiles, ("reads", "writes", "retrieval"),
                             as_of, shared_usage=shared)
