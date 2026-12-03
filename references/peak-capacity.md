# Peak capacity and job scheduling

## Bound shared peak usage

Run `python3 scripts/frugal.py bound-peaks examples/aligned-peak-overlay.json` to combine known background demand and an additional workload. In the example each has a peak of 450 connections. The combined peak is 480–500 because the largest component peaks occur in different windows. Pricing 900 would put this illustrative scope over its Realtime connection allowance.

Use a single scope when billing follows one combined peak. Where the provider sums peaks by project, supply one scope per project. For each UTC bucket, give the reviewed `[floor, peak]` for both `common` and `added`. Both values must describe the same disjoint workload component for the entire bucket. The upper bound adds both peaks within each bucket. The lower bound pairs each peak with the other component's floor. Frugal takes the highest bounds across buckets before summing independently billed scopes.

A null input, missing tail or partial billed scope leaves the upper bound open. Use measurements with enough time resolution to detect meaningful overlap. Results describe a projected combined peak under the reviewed envelopes. [Aligned bounds evidence](../rsi/evidence/bound-aligned-peak-overlays.json) · [Coincident demand in energy measurement](https://www.nrel.gov/docs/fy17osti/68566.pdf#page=15)

## Schedule one job within peak capacity

Run `python3 scripts/frugal.py schedule-headroom examples/phased-headroom.json` when a background job can start at several times. Supply a release, finish deadline, and a complete sequence of existing-load segments in integer ticks of your choice. Capacity and demand describe simultaneous resource use. Each existing segment gives `[low, high]` per meter, with null for an unknown upper level. Give the job's phases in order, with their durations and demands.

Frugal checks every phase against all overlapping segments. A guaranteed start fits all supplied upper levels. A possible start has no proven conflict with the supplied lower levels. The result lists inclusive start ranges and the earliest guaranteed one. In the example the only valid start is tick one. It puts the heavy phase in the quiet part of the profile. Verify the demand, forecast quality and deadline before scheduling real work. [Scheduling evidence](../rsi/evidence/phase-aware-headroom-scheduling.json)

Use `"duration": [2, 5]` for a phase that can take any whole number of ticks in that range. Frugal guarantees a start only if every timing combination fits the upper load estimates and finishes by the deadline. It reports a possible start when at least one complete timing sequence can fit the lower estimates. Phases run consecutively. A possible start can still fail with a longer run or heavier background demand. [Variable timing evidence](../rsi/evidence/variable-phase-headroom-scheduling.json)

When phase timings or background loads vary together, supply named `scenarios`. Each provides its own phases and may override the shared profile. Capacity, release and deadline remain common. The solver intersects guaranteed starts across the supplied scenarios and combines possible starts across them. In [the coupled example](../examples/coupled-headroom.json), both schedules complete in seven ticks even though their phases take different amounts of time. Separate duration ranges would admit a hypothetical ten-tick run. Include credible variation when choosing the scenario set. [Coupled timing evidence](../rsi/evidence/joint-phase-headroom-scenarios.json)

## Combine jobs on one worker

Run `python3 scripts/frugal.py schedule-one-worker examples/serial-headroom.json` for up to twelve fixed-duration jobs that share one worker. Give each job its duration and inclusive `guaranteed` and `possible` start ranges, obtained from a common background profile and reviewed capacity. Every job must complete. The planner finds an earliest possible finish for a complete nonoverlapping schedule. In the example the worker starts the second listed job first to use its earlier window.

Ensure that one job's effects do not invalidate another job's headroom assumptions. Possible starts can describe optimistic placements under lower load. Review environmental consistency before using such a plan. [Serial worker evidence](../rsi/evidence/serial-worker-headroom-scheduling.json)
