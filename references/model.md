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

## Billing-cycle forecast

Use [the series example](../examples/series.json). Version 1 has `scope`, reviewed `source`, start and exclusive end dates, and increasing `points` with exclusive `through` dates and cumulative `usage` maps. Include only fully reported counters. Isolate one billing cycle and one consistent scope. The cut-off is the latest complete snapshot. A meter absent at that point remains unknown.

Expected usage uses the median of up to seven recent interval rates. The low and high envelope includes the observed rates and cycle-to-date average. These are scenarios, with no statistical coverage guarantee. The upward anomaly checks the latest rate against recent comparable intervals using a median absolute deviation threshold. With fewer than four matching historical intervals the anomaly is unknown. A rate jump identifies a window for investigation. Use route, cache, caller, release, and environment dimensions to attribute it.

Supply `limits` by metric for days to exhaustion and remaining usage. For a modeled budget, supply `accounts`, `billable_meters` (meter to unit), `currency`, `coverage`, and `budget`. A complete, priced, current catalog allows an integer-day search for the first projected crossing. The budget status distinguishes a threshold beyond the cycle from an unknown estimate.

Forecasts for rounded billing meters preserve observed precision and use exact ratios for rates and conditional windows. They convert quantities upward at the supported decimal precision, which preserves the correct side of a billing block boundary. Forecast usage still depends on the stated traffic and reporting assumptions. [Rounded forecast evidence](../rsi/evidence/rounded-forecast-billing-precision.json)

## Compare architectures

Measure total system effects at constant workload and product requirements. Use `frontier` with [an alternatives file](../examples/frontier.json) to apply hard constraints first and list all nondominated remaining choices. Include migration cost, ongoing ops and freshness alongside spend and latency. Evaluate static serving, client filtering, precomputed publication, bounded cache, event-driven refresh, and rate-aware background scheduling when applicable. Check correctness, access control, accessibility, SEO, cold cache behavior and outage recovery before adopting a design.

### Replay cache capacity against an ordered workload

```sh
python3 scripts/frugal.py replay-cache examples/cache-trace.json
```

Use a version 1 file with `strategy: "lru"`, 1–16 strictly increasing `capacities` in objects, and 1–20,000 ordered `requests`. Each request is an array of an opaque nonnegative integer ID and the number of bytes a fresh origin response would produce, or `null` if that size is unknown. Map real keys to integers locally. Keep URLs, cookies and personal data outside the trace.

Each replay starts empty. At capacity zero every request goes to origin. At higher capacities the oldest entry by last use is evicted when the cache fills. The report gives origin requests, known bytes and the number of unknown-size misses. Total origin bytes stay unknown when any missed response has unknown size. The model covers one shared object-count cache with cache-eligible traffic. Concurrent fills, content freshness, authorization and provider billing require separate evidence.

To model write expiry, add `"ttl_seconds": 30` and append elapsed whole seconds to every request, producing rows like `[1, 2048, 35]`. Times must be nondecreasing. An entry expires when its write age reaches the TTL. Access updates its place in the eviction order and leaves its expiry time alone. Expiration runs before any explicit invalidation or lookup at that request and appears as a separate count. This model uses one fixed duration and immediate fills. Compare actual intermediary freshness and revalidation behavior before choosing a policy. [Replay evidence](../rsi/evidence/timed-cache-replay.json) · [HTTP caching freshness rules](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.2)

Set `"ttl_basis": "access"` to refresh the idle deadline on each hit. The entry retains its original write time and footprint. The report includes `max_hit_age_seconds`, which can exceed the idle limit. A zero means a hit in the same second as writing. An unavailable age means the replay had no hits. Compare versions and invalidation separately before relying on a freshness requirement. [Idle expiry evidence](../rsi/evidence/cache-idle-expiry-replay.json)

With access-based expiry, set `"max_write_age_seconds": 60` to expire an object when either deadline arrives. A hit can extend the idle deadline within the write-age limit. The report counts each removed entry once, with `expired_by_write_age` tracking the subset whose age deadline came first or tied. The cap controls age since caching. Test actual version changes and invalidation to verify the freshness users need. [Age-bound evidence](../rsi/evidence/cache-absolute-age-cap.json)

Set `"capacity_unit": "bytes"` to size the cache by stored footprint. Append the positive stored byte count after the origin response size and optional time. The untimed row `[1, 2048, 3072]` represents 2,048 transferred bytes and 3,072 resident bytes. Its timed form is `[1, 2048, 35, 3072]`. Capacities can be up to 10¹⁵ bytes. A response too large for a given cache bypasses it and leaves earlier entries available. The report includes peak stored bytes and the number of oversize origin responses. A hit retains the footprint from the last write. Origin transfer can be unknown while the cache footprint remains known. [Byte-capacity evidence](../rsi/evidence/byte-capacity-cache-replay.json)

Set `"max_object_bytes": 1048576` to test an admission limit at the same byte capacity. A missed response that fits the cache but exceeds this limit increments `admission_bypasses`. A limit of zero tests bypassing every object. Compare both origin calls and bytes. An admission limit can protect frequently reused small objects and miss a large response that accounts for most of the transfer. Research on cost-aware replacement and admission considers both size and the cost of a miss. [Admission test](../rsi/evidence/weighted-cache-object-admission.json) · [GreedyDual-Size](https://www.usenix.org/conference/usits-97/cost-aware-www-proxy-caching-algorithms) · [Size-aware TinyLFU](https://arxiv.org/abs/2105.08770)

For timed byte capacities, set `"residency_end_seconds": 3600` at or after the last request. `residency` reports stored byte-seconds for eager expiry at the first deadline and for cleanup at the next request or later removal, up to the chosen horizon. Both models include eviction and invalidation and use the same origin work. For a tariff based on decimal GB-hours, divide byte-seconds by 3,600,000,000,000. Verify the provider's billing unit and cleanup behavior, and include storage, lookup, write and cleanup costs when they apply. Some plans charge for provisioned capacity. [Residency evidence](../rsi/evidence/timed-cache-residency-accounting.json)

If the deployment has independent caches, supply `scope_ids` with one opaque integer per request for up to 64 observed scopes. `scope_local` groups the same workload by cache and reports aggregate work, capacity per scope, and total configured capacity. Compare with the shared replay at the same total capacity. Each invalidation occurs in the scope of its indexed request. Add events where other scopes observe that invalidation. Timed cleanup occurs at the next local request, so a quiet scope can retain expired entries longer. `sum_of_scope_peaks_bytes` adds the individual peaks, which can occur at different times. Supply observed routing and verify cache isolation and coordination costs separately. [Scoped evidence](../rsi/evidence/partitioned-cache-scope-replay.json)

To model explicit cache invalidation, add `"invalidations": [[3, 1], [6, null]]`. Each event applies before the request at its zero-based index. An integer removes that key if present. `null` clears the cache. Keep indices in order. You can list distinct keys at one index or clear the cache there. The report counts discarded entries and the resulting origin work. In addition, compare fresh and served content in an application test. Sending invalidation to the wrong keys can have the same resource counts while serving stale data. [Local invalidation controls](../rsi/evidence/cache-invalidation.json)

A plain object-count LRU can retain the recent requests retained by a smaller one. With byte capacities and oversize bypass, a larger cache can admit a previously bypassed object and evict useful resident data. The byte-capacity replay compares each size directly. Larger object-count sweeps can use reuse-distance algorithms if the measured workload justifies the complexity. [Mattson et al., storage hierarchy evaluation](https://publications.gc.ca/collections/collection_2020/isde-ised/Co22/Co22-315-1972-2-eng.pdf#page=77) · [Bender et al., LRU hit-rate curves](https://doi.org/10.1145/3558481.3591085)

### Count the work behind an unchanged response

A conditional GET can save sending the response body when the client already has the current representation. Count requests reaching the handler, response body bytes, render work, and validator work separately. Computing a digest after rendering keeps that rendering cost. Computing and storing digests on update moves work to publication, including any variants that nobody requests. Check permissions first and test changed versions, language or encoding variants, and missing version evidence. [Matched local HTTP experiment](../rsi/evidence/conditional-payload-work-transfer.json) · [HTTP validator semantics](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2)

When the handler already has a reliable version after authorization, it can keep the digest from the first render in a bounded local cache. The version must cover all dependencies of the exact representation, including renderer and deployment changes. Count lookups and writes, and test capacity, cold starts, and worker routing. In the local experiment the warm case avoided 29 renders and a cyclic workload saved none. [First-read digest experiment](../rsi/evidence/bounded-first-read-http-validator.json)

At cache expiry, a current version can let the cache reuse an unchanged body. Compare the cost of each version check with the full reads it avoids. In a local prototype, a lagging source extended stale responses beyond the full-reload control's exposure, while an unavailable version triggered a full reload. Verify the version's consistency, authorization, behavior during missed invalidations, and the cost of gathering it before adapting this pattern. [Version validation experiment](../rsi/evidence/bounded-cache-version-refresh.json)

A local cache experiment limits optional version checks to a per-window reserve plus conservatively priced full reads already avoided. It preserved freshness in the tested serial replays. Check the incremental price at the billing allowance and tier boundaries before allowing saved reads to fund more checks. The fixture exceeded its limit when the probe price was too low. [Bounded probing experiment](../rsi/evidence/bounded-cache-probe-exploration.json)

Run `python3 scripts/frugal.py replay-revalidation examples/http-revalidation.json` to compare full responses, conditional responses after rendering, and a digest cache filled on first use. Use 1–20,000 ordered, cache-eligible, authorized requests. Each row is `[version_id_or_null, full_body_bytes_or_null, client_has_current]`. The version ID is an opaque integer local to the trace. Assign a distinct ID to every exact authorized representation version. Use `null` when the handler cannot establish the current version before rendering. Set the boolean from independent matching evidence or state it as a scenario assumption. Select up to 16 increasing metadata capacities, including zero if you want the baseline without retention.

All strategies receive the same requests. `conditional_after_render` and the retained strategies share the same projected body transfer and 304 count. The retained rows show how many renders and hashes still occur, alongside metadata lookup, write and eviction counts. `avoided_body` sums only the bodies that became unnecessary, so it can remain exact when some responses in both strategies have unknown size. The replay assumes a cold serial handler and instant cache fills. Test authorization, freshness, concurrency, version lookup costs, compression and actual billing separately. [Example trace](../examples/http-revalidation.json) · [Replay controls](../rsi/evidence/offline-http-validator-replay.json)

For independent worker caches, supply `scope_ids` with one opaque integer per request and up to 64 distinct cache lifetimes. Use a new scope ID after a cold restart. In `scope_local`, each cache starts empty with its own copy of the selected capacity. Compare `sum_of_scope_capacities` with the shared option at the same total capacity. `sum_of_scope_peak_entries` adds individual peaks that may occur at different times. The same conditional responses transfer the same bytes in both models. [Worker routing controls](../rsi/evidence/worker-local-http-validator.json)

For compression changes, compare encoded bytes, compressor work and client-decoded content across complete representative bodies. A 512-byte preview kept most savings on calibration bodies and missed more than 52 KB of savings when compression opportunity appeared later in held-out bodies. Check supported content encodings and costs at the boundary that actually compresses and transfers them. [Compression holdouts](../rsi/evidence/prefix-only-compression-transfer.json) · [HTTP content codings](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.3)

If the same eligible representation is encoded repeatedly, compare per-request encoding with reusing the exact first result. A decision to serve the original body can cost just one metadata entry. Keep independent entry and encoded-byte budgets, and include metadata, version lookup and concurrent buffers in a deployment comparison. The local prototype preserved encoded outputs and saved no CPU work in the tested churn cases. [Versioned encoding evidence](../rsi/evidence/versioned-compression-verdict-reuse.json)

### Test whether overlapping requests can share work

Run `python3 scripts/frugal.py replay-coalescing examples/coalescing-trace.json`. The trace takes 1–20,000 rows of `[opaque_id, origin_bytes_or_null, arrival_ms, origin_duration_ms]` ordered by elapsed arrival time. Include work that would have gone to origin in both alternatives. A request joins an identical operation still in flight and receives its result at completion. A later request arriving at or after completion starts its own operation.

The report compares origin starts, bytes, peak concurrency and response latency. It also gives the number of requests that slowed down and the largest additional wait. The model keeps the input timings fixed and assumes successful equivalent results. Use the same key only when authorization, representation, version and relevant inputs permit sharing the result. Account for provider behavior, cancellation, failures and coordination overhead in a real test. [Local example](../examples/coalescing-trace.json) · [HTTP request collapsing](https://www.rfc-editor.org/rfc/rfc9111.html#section-4) · [Go's singleflight implementation](https://pkg.go.dev/golang.org/x/sync/singleflight)

Add `"wait_budget_ms": 20` to compare a third option. A waiter starts its own request after 20 ms if the shared operation has yet to finish. It then uses the first successful result. Every started fallback counts in full, including one that loses. With the replay's fixed service durations, the added latency per request stays within the wait limit. Real contention, timeouts and fallback responses need separate measurement. In the example, the shorter wait uses all three original origin starts and changes the maximum added wait from 185 ms to 20 ms. [Pinned controls](../rsi/evidence/coalescing-wait-budget.json)

Set `"max_extra_latency_ms": 20` to ask for the least shared wait that achieves the fewest origin starts within that modeled latency limit. The `latency_constrained` report selects standalone when every eligible sharing option makes the original number of calls. Its chosen wait may exceed the allowed added latency when the shared results already finish faster than the standalone alternatives in the supplied trace. Verify the timings and load behavior on held-out traffic before using a selected value. [Exhaustive comparison](../rsi/evidence/coalescing-latency-constrained-selection.json)

In a held-out replay, carrying a trace-selected wait forward exceeded its target when leaders slowed down or followers sped up. Set the explicit wait no higher than the allowed extra delay if the policy relies on that modeled bound. Measure contention and fallback handling separately for the actual application. [Holdout comparison](../rsi/evidence/transferable-coalescing-wait.json)

An optional `worker_ids` array contains one opaque nonnegative integer per request in the same order. Use the scope where an in-flight result can actually be shared, such as one process or a shared cache region. The `worker_local` comparison applies the same waits and latency constraints within those scopes and reports only the worker count. Check both work and latency. A different first call can lead to a different result even with the same keys and traffic. Add coordination costs separately when considering wider sharing. [Worker replay](../rsi/evidence/instance-local-coalescing.json)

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

## Explain a measured change in resource use per request

Run `python3 scripts/frugal.py compare-traffic-mix examples/traffic-mix.json`. In the example, simple and filtered requests both get cheaper to serve. The overall resource rate still rises because more visitors send filtered requests.

For each period, supply an independent request count and total for one additive resource meter, such as outbound bytes. Group the same requests by a stable definition of incoming workload. Use a complete, disjoint partition of at most 64 classes with the same scope, unit and versioned classification identifier in both periods. Use disjoint UTC windows, or identical windows for comparable local replays. Frugal checks that the class counts and resource totals add up. A new or absent active class, missing values, partial coverage, or usage in a class without requests leaves the split unknown.

Results are per 1,000 requests. The mix component holds each class's rate at the average of the two observations. The within-class component holds the mix at the average of the two observations. The exact fractions add to the total change even when the displayed decimals round. Classify what arrives, such as request shape. Cache hits, latency and other outcomes can change because of the implementation. Hidden differences within a class and changes in the measurement process can still affect the split. [Example input](../examples/traffic-mix.json) · [U.S. Census Bureau method](https://www.census.gov/library/publications/1993/demo/p23-186.html)

## Test two assumptions together

Run `python3 scripts/frugal.py suggest-interaction-pairs examples/workload.json --as-of 2026-12-03 --limit 3` to choose which assumptions to test together. The local screen examines variable ranges, nonadditive expressions, shared meter price steps and fresh account credits. It lists possible pairs and how many further pairs were omitted. Copy the pairs worth testing into `interaction_pairs`. The screen uses no scenario simulations, and a suggested pair can have zero effect over the chosen ranges. [Screening validation](../rsi/evidence/structural-financial-pair-screening.json) Add `--prune-inactive` to omit meter-price reasons when conservative bounds place all tested values in one priced segment or block. The same option omits a credit reason when eligible charges always consume the credit or when complete charges always remain within it. Partial billing coverage can establish full consumption from a known lower bound. Equation reasons stay visible. Missing inputs, unknown price segments and unsupported precision leave unresolved price reasons in place. [Meter-pruning validation](../rsi/evidence/inactive-tariff-pair-pruning.json) · [Credit-pruning validation](../rsi/evidence/inactive-credit-pool-screening.json)

In an estimate workload, add `"interaction_pairs": [["sessions", "hit_fraction"]]` at the top level. Both variables need ordinary sensitivity ranges. Frugal holds other assumptions fixed and evaluates the four combinations of the two ranges. The `usage_interaction` and `cost_interaction` fields report how much the combined move from both lower endpoints to both upper endpoints differs from adding the two individual moves from the lower endpoints.

For example, two separate increases may each fit an allowance, while their combination incurs an overage. A positive interaction means the same-direction changes raise the result by more than their separate effects. A negative value means the combined result is lower than the sum would predict. A zero applies to these four points. This test uses modeled scenarios and covers at most eight explicit pairs. Choose ranges that can plausibly occur together. Omit the field or use `--no-sensitivity` to skip the extra work. Missing usage stays unknown, and unavailable, stale or incomplete pricing yields an unknown cost interaction. [Frozen examples](../benchmarks/rsi_paired_sensitivity.py)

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
