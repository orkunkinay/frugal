"""Compose configured drain, organization egress, and scoped relay charges."""

from engine.comparison import compare_workloads

SCOPE = "drain-fanout-month"
UNITS = {"drain-a/hours": "h", "drain-b/hours": "h", "drain-a/events": "count", "drain-b/events": "count",
         "organization/egress_gb": "GB", "relay/service_fee": "USD", "relay/egress_gb": "GB"}
RELAY = dict(currency="USD", fixed=0, sources=["synthetic relay rate"], retrieved="2026-12-02", meters={
    "service_fee": dict(unit="USD", tiers=[dict(up_to=None, price=1)]),
    "egress_gb": dict(unit="GB", tiers=[dict(up_to=None, price=".09")]),
})


def workload(inputs, *, relay):
    hours, events, transfer = (inputs[field] for field in ("hours", "events", "one_copy_gb"))
    quantities = {"drain-a/hours": hours, "drain-b/hours": 0 if relay else hours,
                  "drain-a/events": events, "drain-b/events": 0 if relay else events,
                  "organization/egress_gb": transfer if relay else 2 * transfer,
                  "relay/service_fee": inputs["relay_fee"] if relay else 0, "relay/egress_gb": 2 * transfer if relay else 0}
    terms, variables = [], {}
    for meter, value in quantities.items():
        key = f"quantity_{len(variables)}"
        variables[key] = dict(value=value, evidence="assumed", source="synthetic matched destinations")
        terms.append(dict(meter=meter, unit=UNITS[meter], expression=key, source="modeled delivery scope"))
    delivered_b = inputs.get("alternate_deliveries", events) if relay else events
    metrics = {"destination-a": dict(unit="count", expression=str(events)),
               "destination-b": dict(unit="count", expression=str(delivered_b))}
    accounts = {"drain-a": "supabase-log-drain", "drain-b": "supabase-log-drain",
                "organization": "supabase-pro", "relay": "illustrative-relay"}
    return dict(version=1, scope=SCOPE, workload="same-destination-stream", currency="USD", coverage="complete",
                variables=variables, required_meters=UNITS, terms=terms, metrics=metrics, accounts=accounts)


def compare_fanout(inputs, tariffs):
    baseline, candidate = (workload(inputs, relay=variant) for variant in (False, True))
    shared = dict(version=1, scope=SCOPE, evidence="assumed", source="synthetic organization egress",
                  usage={"organization/egress_gb": dict(unit="GB", value=inputs["extra_egress"])})
    profiles = {**tariffs, "illustrative-relay": RELAY}
    return compare_workloads(baseline, candidate, profiles,
                             ("destination-a", "destination-b"), inputs["as_of"],
                             shared_usage=shared, conditional_delta=True)
