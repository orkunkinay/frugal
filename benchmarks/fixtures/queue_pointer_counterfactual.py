"""Model inline or referenced queue messages over the same logical demand."""

from decimal import Decimal

from engine.comparison import compare_workloads
from engine.queue_chunks import replay_queue_operations

SCOPE = "queue-pointer-month"
UNITS = {"queue/standard_operations": "count", "queue/queues": "count",
         "objects/standard_class_a": "count", "objects/standard_class_b": "count",
         "objects/standard_storage_gb_month": "GB-month", "objects/direct_egress_gb": "GB"}


def workload(inputs, *, pointer):
    original, delivery_reads = inputs["messages"], inputs["deliveries"]
    messages = inputs.get("replacement_messages", original) if pointer else original
    payload = 128 if pointer else inputs["payload"]
    cohort = dict(messages=messages, payload_bytes=payload,
                  metadata_bytes=dict(low=inputs["meta"], high=inputs["meta"]),
                  operations=dict(writes=1, reads=delivery_reads, deletes=1))
    trace = dict(version=1, scope=SCOPE, coverage="complete", empty_pull_reads=0, cohorts=[cohort])
    operation_count = replay_queue_operations(trace)["standard_operations"]
    quantity = {"queue/standard_operations": operation_count, "queue/queues": 1,
                "objects/standard_class_a": inputs["write_objects"] if pointer else 0,
                "objects/standard_class_b": messages * delivery_reads if pointer else 0,
                "objects/standard_storage_gb_month": inputs["retention"] if pointer else 0,
                "objects/direct_egress_gb": Decimal(messages * delivery_reads * inputs["payload"]) / 10**9
                if pointer else 0}
    variables = {}
    terms = []
    for meter, value in quantity.items():
        variable = f"usage_{len(variables)}"
        variables[variable] = dict(value=value, evidence="assumed", source="synthetic queue cohort")
        terms.append(dict(meter=meter, unit=UNITS[meter], expression=variable, source="modeled operation path"))
    metrics = {key: dict(unit=unit, expression=str(value)) for key, unit, value in (
        ("messages", "count", messages), ("deliveries", "count", messages * delivery_reads),
        ("logical_payload", "bytes", messages * inputs["payload"]))}
    return dict(version=1, scope=SCOPE, workload="matched-queue-deliveries", currency="USD", coverage="complete",
                accounts={"queue": "cloudflare-queues-paid", "objects": "cloudflare-r2"}, required_meters=UNITS,
                variables=variables, terms=terms, metrics=metrics)


def compare_pointer(inputs, profiles):
    baseline, candidate = (workload(inputs, pointer=value) for value in (False, True))
    background = {"objects/" + key: dict(unit=UNITS["objects/" + key], value=value)
                  for key, value in inputs["background"].items()}
    shared = dict(version=1, scope=SCOPE, evidence="assumed", source="synthetic account usage", usage=background)
    return compare_workloads(baseline, candidate, profiles, ("messages", "deliveries", "logical_payload"),
                             inputs["as_of"], shared_usage=shared if background else None,
                             conditional_delta=True)
