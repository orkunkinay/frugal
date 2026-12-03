# Workloads, pricing, and forecasts

## Model a path

Express billable resource demand as a product of activity, multiplicity, and unit consumption. An input might be a local measured average, a source-derived relationship, or an explicit scenario assumption. Examples:

- Polling origin requests = sessions × active seconds per session ÷ polling interval × cache miss fraction.
- DB egress = endpoint requests × queries per request × rows per query × bytes per row ÷ 1,000,000,000.
- AI usage = attempts × input or output tokens per attempt. Track model, tool calls, caching and cancellation separately.
- Scheduled job usage = firing count × expected attempts × measured units per attempt. Check overlap, batch sizes and queues.

For a Python `asyncio.gather` that expands a runtime collection, measure scheduled tasks and active work separately. A semaphore can cap active operations while pending tasks still grow with the collection. Measure memory and preserve ordering, failure, and cancellation behavior before adopting a fixed worker pool. [Local task and memory comparison](../rsi/evidence/bounded-async-task-footprint.json)

Check whether sibling work continues after an uncaught failure. Default gather returns the first error while remaining work can continue. A TaskGroup cancels remaining tasks on ordinary unhandled failures and reports an exception group. Test both the caller's response and effects after it returns. [Local failure comparison](../rsi/evidence/async-worker-failure-contract-transfer.json) · [Python task contracts](https://docs.python.org/3.11/library/asyncio-task.html)

Use [the workload example](../examples/workload.json) as a template. Version 1 fields:

| Field | Meaning |
| --- | --- |
| `scope`, `workload` | Billing or analysis boundary and stable comparable workload ID. |
| `currency`, `accounts` | One uppercase currency and map of account alias to pricing profile. Aggregate all workloads that share allowances into the same alias. Repeated profiles are legitimate for independently billed accounts. |
| `coverage` | Defaults to `partial`. Use `complete` only after enumerating every charge in the declared boundary, including fixed fees, shared usage, and required meters. |
| `variables` | Map of variable name to `value`, `evidence` (`measured`, `inferred`, `assumed`), and `source`. Optional `sensitivity` contains two endpoints. A required unavailable input is `null`. |
| `required_meters` | Optional map of expected billable meters to units. An omitted model term for one of these meters produces unknown usage and cost. |
| `terms` | Entries with `meter` (`account/meter`), `unit`, `expression`, and `source` (use a path and line or a measurement reference). Terms with the same meter add before pricing. |
| `metrics` | Optional unpriced policy metrics, each with an expression and unit. Useful for sessions, hit fraction, and end-to-end counters. |
| `scenarios` | Map of scenario name to replacements for variable values. The original input is `expected`. Values can jointly change with growth and burst scenarios. |

Expressions support declared variables, decimal constants, parentheses, and `+ - * /`. Use fractions from 0 to 1 and nonnegative usage. Missing operands propagate to the output. Negative counts, division by zero, and unit conflicts are errors. The expressions are arithmetic only. Author-provided units and workload equations need validation against measurements. A sensitivity sweep varies one input at a time and shows endpoint deltas. Pair correlated changes in labeled scenarios and publish the assumptions.

## Price the usage

Each version 1 price book maps `profiles` to complete definitions. A rate declares `unit`, optional `included`, and marginal `tiers`. Each tier has a cumulative excess-unit boundary `up_to` (`null` for unlimited), a `price`, and an optional unit denominator `per`. With an allowance and no tiers, beyond-allowance pricing is unknown. A free rate uses an explicit zero-priced unlimited tier. An omitted meter or charge is unknown when requested. An omitted fixed fee is unknown, while an explicit 0 is allowed.

Set `billing_increment` on a priced meter when its monthly excess is rounded up. Frugal subtracts the included amount, rounds the excess once, and applies the marginal tiers to `billable_quantity`. The usage value and `beyond_included` retain the physical quantities. Combine usage that shares an account and allowance before pricing. A one-operation overage can occupy a million-operation billing block. [Rounding evidence](../rsi/evidence/rounded-monthly-billable-quantities.json)

Each profile records `currency`, `fixed`, `retrieved`, `sources`, and optional `valid_days`. `credit` offsets only charges on meters flagged `credit_eligible`. Supabase compute credit and Vercel multi-seat or flat-rate agreements may need custom profiles. Regional variants must reflect where each meter is billed. For mixed-region shared credits, define distinct regional meter names in one profile instead of cloning the account. Where usage or pricing is absent, Frugal emits the priced subtotal and unknown charge names. A modeled total covers the declared meters and is still partial if the declared inventory is partial. It can differ from invoice totals due to tax, rounding, discounts, region, billing boundaries, and omitted products.

### Price the next operation

`python3 scripts/frugal.py marginal-price examples/marginal-price.json --as-of 2026-12-02` bounds the modeled change in a bill when an operation adds one quantity to one meter. Provide a reviewed `profile`, `meter`, `unit`, `quantity`, and `current` usage with `low` and `high` for the whole account in the billing cycle. Equal bounds mean exact current usage. A null `high` means no known maximum. Include current usage from other applications that share the allowance. An override file can provide negotiated rates through `--pricing`.

The report separates gross meter charges from conservative net bounds after eligible credits. It checks interior tier crossings, where costs may exceed a calculation based only on the endpoints. Nonterminating decimal bounds round outwards. Stale or incomplete rates leave the price unknown. The R2 example prices one request at the allowance boundary, where it triggers a $4.50 billing block. One more request inside that same block adds zero under the dated tariff. With current usage between 1,000,000 and 1,000,001, the next request could add anywhere from $0 to $4.50. Price combined usage separately when operations share tiers or credits. [Marginal pricing evidence](../rsi/evidence/continuous-marginal-meter-bounds.json) · [Rounded meter evidence](../rsi/evidence/rounded-marginal-meter-bounds.json) · [R2 tariff](https://developers.cloudflare.com/r2/pricing/)

For an eligible meter, optionally provide `other_eligible_gross` with `low` and `high` in the profile's currency. Include only gross charges from other eligible meters in the same account and cycle. A null upper bound means unknown, and omitting the field uses zero through unbounded. Frugal combines those bounds with charges already accrued on the selected meter and finds the net price across any credit crossings. [Shared credit evidence](../rsi/evidence/position-aware-marginal-credit-bounds.json)

For a change that affects multiple meters with the same monthly credit, put all changes into the same `compare-workloads` scenario. In a local control, two $8 additions each fit a $10 credit when quoted individually. The whole account's modeled cost still rose by $6. [Joint credit experiment](../rsi/evidence/joint-increment-shared-credit.json)

## Budget checks with incomplete usage

Run `python3 scripts/frugal.py quote-usage-bounds examples/reviewed-usage-bounds.json --as-of 2026-12-03` to price exact quantities or reviewed lower and upper bounds for one account and billing window. Use the measured usage format with explicit `coverage`, `accounts`, `currency` and an optional `budget`. Keep unknown usage null and supply any independently supported bounds in `usage_bounds`. A lower bound may also come from a suitable reviewed reconciliation export. Preserve the separation between raw, estimated and billed inputs.

The example establishes at least $60 in modeled charges against a $50 budget, even though image billing is unknown. A clear result within budget requires complete scope, available upper bounds and fresh tariffs. The tool applies one modeled credit per account and compares exact charges before rounding bounds outward. Use one currency and include every applicable billing account. Provider adjustments and terms outside the modeled tariff still require review. [Input example](../examples/reviewed-usage-bounds.json) · [Validation](../rsi/evidence/monotone-usage-charge-bounds.json)

Add `--require-within` for a CI budget check. It exits successfully when a fresh, complete upper bound fits the declared budget. Proven violations and unresolved bounds return exit code 1, and malformed inputs or a missing budget return code 2. The JSON report is the same as the ordinary quote for valid inputs. Use the normal correctness and demand checks alongside it. [CLI controls](../rsi/evidence/usage-bound-budget-cli-gate.json)

Add `usage_partitions` when a reviewed whole-unit total covers a set of nonoverlapping usage meters. Each entry lists that exact `total` and its account-qualified `meters`. Use the same billing window, account and unit for all members. Check that each member appears in only one partition. A partition with conflicting quantities is invalid. `quote-usage-bounds` uses the relationship when every rate in the partition is linear without allowances or billing blocks and all members share credit eligibility. Otherwise it uses the independent bounds and reports the group as unapplied. Coverage, scope and price freshness still govern the budget result. The separate reading-threshold command requires independent limits. [Example input](../examples/reviewed-usage-partitions.json) · [Paired gate evidence](../rsi/evidence/reviewed-usage-partition-quotes.json)

Run `python3 scripts/frugal.py quote-usage-bounds examples/reviewed-usage-partitions.json --as-of 2026-12-03 --require-within`. This synthetic account has one million aggregate cache units without an exact split. The reviewed total gives a $24.40–$28.00 range and clears the example's $28 cap. Independent meter limits give a $24.00–$28.40 range and leave the result open. Use this input shape only when the exact total is independently established.

Use `python3 scripts/frugal.py budget-reading-threshold examples/budget-reading-workload.json --meter web/origin_gb --first 0 --last 1000 --as-of 2026-12-03` to find what one missing measurement could establish. Search over whole units in a reviewed range. In the example, a reading up to 833 GB fits the modeled $50 budget, while 834 GB and above exceed it. Changing other usage or allowances can move the cutoff. A null threshold means that one reading cannot establish that result under the current inputs. [Threshold example](../examples/budget-reading-workload.json) · [Validation](../rsi/evidence/prepared-budget-reading-thresholds.json)

## Understand why a bill changed

Run `python3 scripts/frugal.py attribute-bill-change examples/bill-change.json --pricing examples/bill-change-prices.json`. In the synthetic example the invoice rises $46. The supplied tariff model explains $40 of that change, with $25 attributed to usage and $15 to tariff changes. The other $6 stays unexplained.

Each sample uses the measured usage format with a complete billing cycle, explicit UTC `window`, account aliases in `accounts` and a historical `price_at` date within the cycle. Supply the same scope, accounts, meter meanings and units across both cycles. Choose archived price profiles reviewed for the entire corresponding cycle. This comparison uses one tariff and one set of credits in each cycle. Mid-cycle plan changes require separate evidence and billing calculations.

Frugal prices both usage sets under both tariff sets. It averages the usage effect under the two tariffs and assigns the remaining modeled change to tariffs. The reported interaction gives the difference between the two usage effects and is already reflected in the pair of contributions. Optional same-currency `cost` entries provide settled invoice totals for the same scope. Compare the unexplained amount with separately documented tax, adjustments, credits or charges before attributing it.

Missing, stale or incompatible inputs can leave the split unknown. The calculation identifies modeled contributors at the billing level. Use route and client data to determine why a usage meter changed. [Example usage](../examples/bill-change.json) · [Example tariffs](../examples/bill-change-prices.json) · [Paired evidence](../rsi/evidence/bill-change-attribution.json)

## Billing-cycle forecast

Use [the series example](../examples/series.json). Version 1 has `scope`, reviewed `source`, start and exclusive end dates, and increasing `points` with exclusive `through` dates and cumulative `usage` maps. Include only fully reported counters. Isolate one billing cycle and one consistent scope. The cut-off is the latest complete snapshot. A meter absent at that point remains unknown.

Expected usage uses the median of up to seven recent interval rates. The low and high envelope includes the observed rates and cycle-to-date average. These are scenarios, with no statistical coverage guarantee. The upward anomaly checks the latest rate against recent comparable intervals using a median absolute deviation threshold. With fewer than four matching historical intervals the anomaly is unknown. A rate jump identifies a window for investigation. Use route, cache, caller, release, and environment dimensions to attribute it.

Supply `limits` by metric for days to exhaustion and remaining usage. For a modeled budget, supply `accounts`, `billable_meters` (meter to unit), `currency`, `coverage`, and `budget`. A complete, priced, current catalog allows an integer-day search for the first projected crossing. The budget status distinguishes a threshold beyond the cycle from an unknown estimate.

Forecasts for rounded billing meters preserve observed precision and use exact ratios for rates and conditional windows. They convert quantities upward at the supported decimal precision, which preserves the correct side of a billing block boundary. Forecast usage still depends on the stated traffic and reporting assumptions. [Rounded forecast evidence](../rsi/evidence/rounded-forecast-billing-precision.json)

### Replay historical workload mixes

Set `"aligned_replay": true` in a priced forecast to estimate what a repeat of each recent usage mix would cost. Run `python3 scripts/frugal.py forecast examples/aligned-replay-series.json --as-of 2026-12-03` to try it. The example compares a $11.35–$16.85 range for historical mixes with $22.10 when all meter peaks are projected together. Both use synthetic traffic.

The replay takes adjacent pairs from the last eight snapshot dates at or before the complete cutoff. It requires at least two pairs with final readings for every billed meter and a complete scope with current prices. It projects each pair's average daily usage as a constant rate until cycle end. Irregular windows use their actual duration. Provisional or missing readings exclude both adjacent pairs. Each projected total applies the same tariffs, allowances and credits as ordinary pricing.

A new workload mix can exceed every previous case. Use the dated results to compare scenarios. Ordinary budget and event forecasts keep their existing inputs and results. [Example](../examples/aligned-replay-series.json) · [Paired evidence](../rsi/evidence/aligned-usage-replay.json)

### Bound shared peak usage

Run `python3 scripts/frugal.py bound-peaks examples/aligned-peak-overlay.json` to combine known background demand and an additional workload. In the example each has a peak of 450 connections. The combined peak is 480–500 because the largest component peaks occur in different windows. Pricing 900 would put this illustrative scope over its Realtime connection allowance.

Use a single scope when billing follows one combined peak. Where the provider sums peaks by project, supply one scope per project. For each UTC bucket, give the reviewed `[floor, peak]` for both `common` and `added`. Both values must describe the same disjoint workload component for the entire bucket. The upper bound adds both peaks within each bucket. The lower bound pairs each peak with the other component's floor. Frugal takes the highest bounds across buckets before summing independently billed scopes.

A null input, missing tail or partial billed scope leaves the upper bound open. Use measurements with enough time resolution to detect meaningful overlap. Results describe a projected combined peak under the reviewed envelopes. [Aligned bounds evidence](../rsi/evidence/bound-aligned-peak-overlays.json) · [Coincident demand in energy measurement](https://www.nrel.gov/docs/fy17osti/68566.pdf#page=15)

### Schedule one job within peak capacity

Run `python3 scripts/frugal.py schedule-headroom examples/phased-headroom.json` when a background job can start at several times. Supply a release, finish deadline, and a complete sequence of existing-load segments in integer ticks of your choice. Capacity and demand describe simultaneous resource use. Each existing segment gives `[low, high]` per meter, with null for an unknown upper level. Give the job's phases in order, with their durations and demands.

Frugal checks every phase against all overlapping segments. A guaranteed start fits all supplied upper levels. A possible start has no proven conflict with the supplied lower levels. The result lists inclusive start ranges and the earliest guaranteed one. In the example the only valid start is tick one. It puts the heavy phase in the quiet part of the profile. Verify the demand, forecast quality and deadline before scheduling real work. [Scheduling evidence](../rsi/evidence/phase-aware-headroom-scheduling.json)

Use `"duration": [2, 5]` for a phase that can take any whole number of ticks in that range. Frugal guarantees a start only if every timing combination fits the upper load estimates and finishes by the deadline. It reports a possible start when at least one complete timing sequence can fit the lower estimates. Phases run consecutively. A possible start can still fail with a longer run or heavier background demand. [Variable timing evidence](../rsi/evidence/variable-phase-headroom-scheduling.json)

When phase timings or background loads vary together, supply named `scenarios`. Each provides its own phases and may override the shared profile. Capacity, release and deadline remain common. The solver intersects guaranteed starts across the supplied scenarios and combines possible starts across them. In [the coupled example](../examples/coupled-headroom.json), both schedules complete in seven ticks even though their phases take different amounts of time. Separate duration ranges would admit a hypothetical ten-tick run. Include credible variation when choosing the scenario set. [Coupled timing evidence](../rsi/evidence/joint-phase-headroom-scenarios.json)

### Combine jobs on one worker

Run `python3 scripts/frugal.py schedule-one-worker examples/serial-headroom.json` for up to twelve fixed-duration jobs that share one worker. Give each job its duration and inclusive `guaranteed` and `possible` start ranges, obtained from a common background profile and reviewed capacity. Every job must complete. The planner finds an earliest possible finish for a complete nonoverlapping schedule. In the example the worker starts the second listed job first to use its earlier window.

Ensure that one job's effects do not invalidate another job's headroom assumptions. Possible starts can describe optimistic placements under lower load. Review environmental consistency before using such a plan. [Serial worker evidence](../rsi/evidence/serial-worker-headroom-scheduling.json)

## Compare architectures

[Architecture comparison guide](compare-workloads.md#compare-architectures)

### Replay cache capacity against an ordered workload

[Cache capacity replay](delivery-replays.md#replay-cache-capacity-against-an-ordered-workload)

### Count the work behind an unchanged response

[Unchanged-response replay](delivery-replays.md#count-the-work-behind-an-unchanged-response)

### Test whether overlapping requests can share work

[Request sharing replay](delivery-replays.md#test-whether-overlapping-requests-can-share-work)

## Compare projected workloads at matched demand

[Matched-demand workload comparison](compare-workloads.md#compare-projected-workloads-at-matched-demand)

## Explain a measured change in resource use per request

Run `python3 scripts/frugal.py compare-traffic-mix examples/traffic-mix.json`. In the example, simple and filtered requests both get cheaper to serve. The overall resource rate still rises because more visitors send filtered requests.

For each period, supply an independent request count and total for one additive resource meter, such as outbound bytes. Group the same requests by a stable definition of incoming workload. Use a complete, disjoint partition of at most 64 classes with the same scope, unit and versioned classification identifier in both periods. Use disjoint UTC windows, or identical windows for comparable local replays. Frugal checks that the class counts and resource totals add up. A new or absent active class, missing values, partial coverage, or usage in a class without requests leaves the split unknown.

Results are per 1,000 requests. The mix component holds each class's rate at the average of the two observations. The within-class component holds the mix at the average of the two observations. The exact fractions add to the total change even when the displayed decimals round. Classify what arrives, such as request shape. Cache hits, latency and other outcomes can change because of the implementation. Hidden differences within a class and changes in the measurement process can still affect the split. [Example input](../examples/traffic-mix.json) · [U.S. Census Bureau method](https://www.census.gov/library/publications/1993/demo/p23-186.html)

## Test two assumptions together

Run `python3 scripts/frugal.py suggest-interaction-pairs examples/workload.json --as-of 2026-12-03 --limit 3` to choose which assumptions to test together. The local screen examines variable ranges, nonadditive expressions, shared meter price steps and fresh account credits. It lists possible pairs and how many further pairs were omitted. Copy the pairs worth testing into `interaction_pairs`. The screen uses no scenario simulations, and a suggested pair can have zero effect over the chosen ranges. [Screening validation](../rsi/evidence/structural-financial-pair-screening.json) Add `--prune-inactive` to omit meter-price reasons when conservative bounds place all tested values in one priced segment or block. The same option omits a credit reason when eligible charges always consume the credit or when complete charges always remain within it. Partial billing coverage can establish full consumption from a known lower bound. Equation reasons stay visible. Missing inputs, unknown price segments and unsupported precision leave unresolved price reasons in place. [Meter-pruning validation](../rsi/evidence/inactive-tariff-pair-pruning.json) · [Credit-pruning validation](../rsi/evidence/inactive-credit-pool-screening.json)

In an estimate workload, add `"interaction_pairs": [["sessions", "hit_fraction"]]` at the top level. Both variables need ordinary sensitivity ranges. Frugal holds other assumptions fixed and evaluates the four combinations of the two ranges. The `usage_interaction` and `cost_interaction` fields report how much the combined move from both lower endpoints to both upper endpoints differs from adding the two individual moves from the lower endpoints.

For example, two separate increases may each fit an allowance, while their combination incurs an overage. A positive interaction means the same-direction changes raise the result by more than their separate effects. A negative value means the combined result is lower than the sum would predict. A zero applies to these four points. This test uses modeled scenarios and covers at most eight explicit pairs. Choose ranges that can plausibly occur together. Omit the field or use `--no-sensitivity` to skip the extra work. Missing usage stays unknown, and unavailable, stale or incomplete pricing yields an unknown cost interaction. [Frozen examples](../benchmarks/rsi_paired_sensitivity.py)

## Sweep a candidate assumption

[Sampled workload sweeps](compare-workloads.md#sweep-a-candidate-assumption)

## Compare an exact demand range

[Exact demand comparisons](compare-workloads.md#compare-an-exact-demand-range)

### Compare rounded billing units

[Rounded billing comparisons](compare-workloads.md#compare-rounded-billing-units)

## Forecast a scheduled event

To price a scenario separately from the ordinary forecast, add an `events` list to the series document:

```json
{"events": [{"meter": "app/transfer", "unit": "MB", "start": "2026-11-20", "end": "2026-11-22", "rate_per_day": 300, "source": "Approved launch schedule and tested per-day envelope"}]}
```

Dates are inclusive at the start and exclusive at the end. An event replaces the expected daily increment only in that window, which must be in the unobserved portion of the cycle. Use the measured meter's unit. Windows cannot overlap for one meter. The additional `conditional` section reports usage and any configured price model. The ordinary forecast and budget decision retain their original meaning. Conditional pricing is subject to its listed pricing coverage and freshness. If a schedule changes, revise the scenario instead of interpreting it as measured usage.


Mark a dated snapshot with `"complete": false` when its data is provisional. Frugal leaves its values outside the cumulative forecast and reports the latest known complete cutoff separately. Unmarked snapshots carry the existing assumption of completeness. Keep explicit final zeros when the provider confirms them. A series of provisional snapshots alone has no observed baseline.

Set `"headroom_at": "2026-12-05"` to project configured meter allowances through a particular date, from the latest finalized snapshot through cycle end. The `headroom` section retains reported usage and remaining allowance, then gives estimated usage, remaining allowance and excess for the low, expected and high ordinary usage scenarios. A meter missing at the latest finalized snapshot stays unknown. Historical rates can miss spikes, and conditional events have their own projection. [Local controls](../rsi/evidence/unreported-allowance-headroom.json)

Set `"headroom_cost": true` alongside that date to apply the existing cycle tariff to the reported and estimated usage. `at_reported_usage` and the three modeled cases include the whole-cycle fixed fee, included usage, tiers and eligible credits. If the model has a `budget`, each case gives the remaining amount or excess. Treat these figures as projected cycle charges at those usage levels. Invoices, charges outside the supplied scope and delayed provider reports require separate evidence. [Priced controls](../rsi/evidence/priced-reporting-gap-headroom.json)

When you also supply `events`, `headroom.conditional` gives a separate forecast with each event clipped to the selected date. `headroom.cost.conditional` prices that case when cost headroom is enabled. Use independently justified event rates and inspect the applied dates. The ordinary and full-cycle results retain their own assumptions. [Clipped event controls](../rsi/evidence/conditional-reporting-gap-headroom.json)

When a meter is missing at the cutoff, `last_observed` can show its latest usable historical amount and age relative to the cutoff. It stays outside the current usage, price and budget calculation. A conflicting unit or decreasing historical counter produces `history_warning` instead.

Set `"weekday": true` on a cumulative series to evaluate a separate weekday estimate. A meter needs at least 21 consecutive daily increments. Frugal fits medians by weekday, holds out the most recent seven days, and emits a projection only if that holdout's absolute error drops by at least 20%. The result can miss a change in future demand. Ordinary usage, prices, and budget decisions keep their existing basis. [Forecast accuracy and time-series evaluation](https://otexts.com/fpp3/toolbox.html)
