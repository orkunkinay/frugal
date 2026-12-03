# Compare workloads and architectures

## Compare architectures

Measure total system effects at constant workload and product requirements. Use `frontier` with [an alternatives file](../examples/frontier.json) to apply hard constraints first and list all nondominated remaining choices. Include migration cost, ongoing ops and freshness alongside spend and latency. Evaluate static serving, client filtering, precomputed publication, bounded cache, event-driven refresh, and rate-aware background scheduling when applicable. Check correctness, access control, accessibility, SEO, cold cache behavior and outage recovery before adopting a design.

For static publishing, count work per build as well as work per visit. A Next.js child `generateStaticParams` runs for each parent parameter set. One complete route publication reduced four fixture requests to one while increasing response-body bytes. A truncated publication built successfully and omitted a required page. Before switching designs, verify the exported route set against an independent expected list. Include bytes, publication creation, rebuild frequency, freshness and the behavior for empty groups. [Next.js generation behavior](https://nextjs.org/docs/app/api-reference/functions/generate-static-params) · [Local static export replay](../rsi/evidence/next-static-route-catalog.json)

The repository scan flags direct HTTP URL literals in exported `generateStaticParams` function bodies under conventional dynamic App Router paths. Review delegated helpers, SDK calls, cache behavior, and build fanout separately. A source call establishes a place to measure. Actual requests and charges depend on the build and cache configuration. [Static evidence controls](../rsi/evidence/next-static-build-fetch-evidence.json)

Measure response-body bytes after the encoding your client actually negotiates. The same catalog was larger as one flat JSON body and smaller after gzip than four individually compressed responses. Grouping item IDs by category also removed repeated labels before compression. Check minimum compression thresholds, selective readers, and both high- and low-reuse catalogs. Keep compression CPU and the cost of publishing separate in the comparison. [Loopback transfer replay](../rsi/evidence/build-publication-transfer-encoding.json) · [HTTP content negotiation](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.3)

Run `python3 scripts/frugal.py check-route-publication examples/route-publication.json` before a static build that consumes a route publication. Supply the required route keys and generation from a separate authority. Use the same key representation in both inventories. The command reports missing and unexpected counts without printing keys. Missing generations or incomplete coverage can leave the decision unresolved. Both unresolved and failed checks exit with status 1, so they can block a build without starting it. [Runnable example](../examples/route-publication.json) · [Gate evidence](../rsi/evidence/route-publication-quality-gate.json)

Stage the reviewed snapshot in a build-owned directory and consume those same bytes through compilation. In the local experiment an upstream replacement after review had no effect on the staged build. The renderer could still omit a page, which the post-build check caught. Keep independent checks on exported routes, rendered content, permissions and data freshness. The complete candidate's `output_sha256.public_routes` uses an order-independent fingerprint for [measured output checks](policy.md). [Next.js handoff replay](../rsi/evidence/next-publication-preflight.json)

For a catalog divided into immutable groups, compare one trusted digest manifest with separate conditional reads. Cache within the reviewed access scope and verify reused bytes. Low churn can avoid unchanged requests. In the eight-group replay the manifest added body bytes and saved enough HTTP/1.1 headers to reduce total response bytes on the warm path. Cold and fully changed catalogs transferred more. Keep the previous publication available when a digest or completeness check fails, subject to the application's freshness requirements. [Shard replay](../rsi/evidence/shard-manifest-revalidation.json) · [Conditional HTTP requests](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2)

Repeat the comparison over the deployed protocol. HTTP/2 header compression reversed the full manifest's transfer advantage in the warm fixture. A validated cached manifest could use its own conditional request and avoid the descriptor body on an unchanged generation. When the generation changed, fetching the whole manifest still increased HTTP/2 response bytes. Price requests and bytes separately before selecting a strategy. [Matched transport replay](../rsi/evidence/shard-manifest-http-transport.json)

### Compare uncertain alternatives

Use `"mode": "intervals"` with `frontier` when values are uncertain. Each metric accepts a number or `{ "low": x, "high": y }`. An alternative enters `feasible` only if the full range meets each constraint. `uncertain` identifies missing or straddled limits that need more evidence. One option dominates another only if its worst bound is no worse than the other's best bound on every objective, with a strict improvement on at least one. Ranges alone cannot show how alternatives respond to the same change in demand.

Use `"mode": "paired-scenarios"` when you have numbers for the same traffic or load cases. Declare the `scenarios` list and put each scenario's metrics under its name in every alternative. Optional `match: ["requests"]` checks that the listed demand counters agree for each case. Quality thresholds apply to every scenario, and the report names the scenario for any failed or unknown constraint.

An optional `"regret_metric": "cost"` shows how far each viable option is from the best cost in each case. `winners` identifies the nondominated options with the smallest worst gap. Use one objective and the same unit across all scenarios. Frugal first applies every hard constraint, then lists the alternatives that set each reference. Adding a scenario or a viable option can change the choice even when the added option does poorly overall. Run `python3 scripts/frugal.py frontier examples/paired-frontier.json` to see the report. [Planning under uncertainty](https://arxiv.org/abs/2203.01420) · [Local evidence](../rsi/evidence/scenario-regret-frontier.json)

Set `"regret_sensitivity": true` to see how much the choice depends on one scenario or reference alternative. `scenarios_without` omits one scenario from the regret score and keeps the original quality screen and Pareto shortlist. `reference_options_without` removes one option that alone set a scenario reference and recomputes the frontier among the remaining viable options. Both are diagnostic comparisons. Keep credible scenarios and alternatives in the primary decision. [Sensitivity evidence](../rsi/evidence/scenario-regret-dependence.json)

## Compare projected workloads at matched demand

```sh
python3 scripts/frugal.py compare-workloads direct.json cached.json --demand requests --as-of 2026-11-30
```

Supply two workload models with the same scope, workload ID, currency and scenario names. Repeat `--demand` for every metric that needs to match, such as requests and payload bytes. Each specified metric must have the same unit and value on both sides in every scenario. Model complete affected billing scopes and include changed fees, credits and services. Pair matching scenarios only when latency, freshness, access and other product requirements also match. The tool checks modelled demand. It cannot verify product equivalence or an inventory declared complete.

Each delta is candidate minus baseline. A total stays unknown when coverage is partial, a charge is unavailable or pricing is stale. Meter lines show both sides and distinguish a missing entry from an explicit zero. Vary reuse and demand across representative scenarios before drawing a break-even conclusion. Use the [net-value calculation](rsi.md) to account for migration and operating effort.

For text inference, model regular input, cache reads, cache writes and output separately. Shortening a prefix can cross a provider's cache eligibility threshold. With the same modeled demand, this saved money on a one-off or fragmented workload and increased the cost of a frequently reused prefix. Verify actual token categories, reuse and output quality before changing a prompt. [Local pricing experiment](../rsi/evidence/prompt-shortening-under-cache-threshold.json) · [Provider example of the cache eligibility crossover](https://developers.openai.com/api/docs/guides/prompt-caching)


Use `--shared-usage common.json` when other projects or features consume the same account allowance. The version 1 file contains the comparison `scope`, an `evidence` label (`measured`, `inferred`, or `assumed`), a `source`, and a `usage` map of account-qualified meters to `unit` and `value`. Supply only unchanged usage in the same cycle and accounts. Frugal adds it to both bills before pricing and keeps matched application demand separate. A missing shared quantity keeps the affected bill unknown.

Pass `--conditional-delta` to test whether the difference can still be bounded when the full bills are unknown. Both alternatives need complete coverage and the same fresh account profiles. An unknown fixed fee under the same profile can cancel. An unknown charge explicitly listed under shared usage can cancel when both variants add the same known amount to that meter. A shared eligible credit can still widen the range. [Common charge evidence](../rsi/evidence/conditional-shared-usage-delta.json)

When known local usage differs on a shared meter whose common usage is unknown, Frugal checks the cheapest and most expensive marginal rates across all possible common quantities. The meter needs a complete tariff and its changed charges must be outside any active credit. Read the signed `conditional_delta` separately from the ordinary bill and delta fields. `undecided` means the range allows a tie or both signs. On a sweep, each point can carry a conditional result. The sweep's ties and brackets still use fully priced deltas. [Marginal bound evidence](../rsi/evidence/unknown-shared-meter-position.json)

## Sweep a candidate assumption

Pass `--sweep axis.json` to `compare-workloads` with default-only models. To vary the candidate's `reuse` variable, use:

```json
{"version": 1, "variable": "reuse", "values": [0, "0.2", "0.4", "0.5", "0.6", 1]}
```

Supply 2–20 strictly increasing values. The baseline stays fixed, and demand must still match at every point. A sweep gives per-point projected deltas, exact sampled ties and brackets between adjacent known values of opposite signs. Costs may move in both directions as tiers or storage change. Unknown points break adjacency. A narrow grid can miss crossings.

Set `"apply_to": "both"` in the axis file to vary one declared variable in both workloads. Include each shared demand metric with `--demand`. The sweep checks matching units and values at every sample.

```sh
python3 scripts/frugal.py compare-workloads examples/d1-index-sweep/full.json \
  examples/d1-index-sweep/partial.json --demand archive --as-of 2026-12-03 \
  --sweep examples/d1-index-sweep/axis.json --shared-usage examples/d1-index-sweep/shared-usage.json
```

This example varies monthly demand for three archived listings per batch while holding new archived inserts and all common usage fixed. It uses local D1 row and storage measurements with assumed monthly volumes. With the modeled allowances already in use, the partial index is cheaper at 600,000 batches and more expensive at 650,000. [Matched samples and headroom controls](../rsi/evidence/matched-demand-cost-sweep.json) · [Local measurements](../docs/rsi.md#compare-partial-and-full-indexes)

## Compare an exact demand range

```sh
python3 scripts/frugal.py compare-meter-demand examples/d1-index-sweep/exact.json --as-of 2026-12-03
```

Supply a common demand unit, whole-number bounds, and one varying meter per alternative. Each meter uses `offset + per_demand × demand`. Include known usage sharing the meter's allowance in its offset. List all other relevant account usage, including credit-eligible meters, under `fixed_usage`. Use `coverage: "complete"` only when the quantities and accounts cover the intended scope. Frugal applies each account's fee, allowance and remaining credit to the supplied volumes.

The result gives inclusive ranges where the candidate is cheaper, tied, more expensive or unknown. With the D1 example's assumed volumes and monthly headroom, the partial index is cheaper through 622,222 batches and the full index is cheaper from 622,223. Rates must be fresh. Continuous tariffs and rounded fixed meters are supported by default. Missing rates or cost inputs leave affected ranges unknown. [Annotated evidence](../rsi/evidence/priced-meter-demand-ranges.json)

You can also reuse the same workload files as a sampled comparison. Set `"mode": "exact"` with `first` and `last` in the sweep file.

```sh
python3 scripts/frugal.py compare-workloads examples/d1-index-sweep/full.json \
  examples/d1-index-sweep/partial.json --demand archive --as-of 2026-12-03 \
  --sweep examples/d1-index-sweep/exact-axis.json --shared-usage examples/d1-index-sweep/shared-usage.json
```

Each workload needs one linearly changing meter and a matching demand metric equal to the sweep variable. Frugal checks that the equations stay linear and keep exact decimal precision over the supplied range. An unknown offset on the varying meter needs a reviewed value or a sampled comparison. [Extraction evidence](../rsi/evidence/derive-exact-affine-workload-axis.json)

For several linearly changing meters, include `"joint": true` in the exact axis file. Frugal supports up to 16 varying meters per workload and applies each account credit once. Measure all shared demand drivers, including both archive listings and inserts in the D1 example. When both increase together, the partial index can be cheaper at low and high demand while the full index costs less in the middle. Use a sampled sweep for nonlinear usage or rounded varying meters in joint mode. [Joint workload fixture](../benchmarks/rsi_joint_workload_axis.py) · [Paired evidence](../rsi/evidence/price-joint-workload-axis.json)

Joint exact mode also accepts a workload with only fixed fees and constant meter quantities. The demand metric still has to match. Use this case to compare a flat-price plan with usage pricing. Include traffic charges if the flat subscription also has usage allowances. [Fixed-cost controls](../rsi/evidence/constant-cost-workload-axis.json)

### Compare rounded billing units

```sh
python3 scripts/frugal.py compare-meter-demand examples/r2-rounded-crossover.json \
  --rounding-segments 16 --as-of 2026-12-03
```

For a workload sweep, set `"rounding_segments": 16` in the exact axis file. The option supports one varying meter per alternative. Set a refinement budget from zero through 1,024 stretches. A zero budget uses only analytic bounds. Uncovered tariffs and unresolved rounded ranges stay unknown.

The R2 example assumes that the lower-operation alternative uses ten additional billed buckets and that other charges are equal. Under these hypothetical conditions it becomes cheaper from 500,001 jobs. The result uses the published Class A Standard prices and leaves actual traffic and invoice scope to the caller. [Rounded workflow evidence](../rsi/evidence/price-rounded-workload-axis.json) · [R2 pricing](https://developers.cloudflare.com/r2/pricing/#r2-pricing)
