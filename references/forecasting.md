# Billing forecasts

## Billing-cycle forecast

Use [the series example](../examples/series.json). Version 1 has `scope`, reviewed `source`, start and exclusive end dates, and increasing `points` with exclusive `through` dates and cumulative `usage` maps. Include only fully reported counters. Isolate one billing cycle and one consistent scope. The cut-off is the latest complete snapshot. A meter absent at that point remains unknown.

Expected usage uses the median of up to seven recent interval rates. The low and high envelope includes the observed rates and cycle-to-date average. These are scenarios, with no statistical coverage guarantee. The upward anomaly checks the latest rate against recent comparable intervals using a median absolute deviation threshold. With fewer than four matching historical intervals the anomaly is unknown. A rate jump identifies a window for investigation. Use route, cache, caller, release, and environment dimensions to attribute it.

Supply `limits` by metric for days to exhaustion and remaining usage. For a modeled budget, supply `accounts`, `billable_meters` (meter to unit), `currency`, `coverage`, and `budget`. A complete, priced, current catalog allows an integer-day search for the first projected crossing. The budget status distinguishes a threshold beyond the cycle from an unknown estimate.

Forecasts for rounded billing meters preserve observed precision and use exact ratios for rates and conditional windows. They convert quantities upward at the supported decimal precision, which preserves the correct side of a billing block boundary. Forecast usage still depends on the stated traffic and reporting assumptions. [Rounded forecast evidence](../rsi/evidence/rounded-forecast-billing-precision.json)

### Replay historical workload mixes

Set `"aligned_replay": true` in a priced forecast to estimate what a repeat of each recent usage mix would cost. Run `python3 scripts/frugal.py forecast examples/aligned-replay-series.json --as-of 2026-12-03` to try it. The example compares a $11.35–$16.85 range for historical mixes with $22.10 when all meter peaks are projected together. Both use synthetic traffic.

The replay takes adjacent pairs from the last eight snapshot dates at or before the complete cutoff. It requires at least two pairs with final readings for every billed meter and a complete scope with current prices. It projects each pair's average daily usage as a constant rate until cycle end. Irregular windows use their actual duration. Provisional or missing readings exclude both adjacent pairs. Each projected total applies the same tariffs, allowances and credits as ordinary pricing.

A new workload mix can exceed every previous case. Use the dated results to compare scenarios. Ordinary budget and event forecasts keep their existing inputs and results. [Example](../examples/aligned-replay-series.json) · [Paired evidence](../rsi/evidence/aligned-usage-replay.json)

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

## Daily operation quotas

Run `python3 scripts/frugal.py check-daily-quota examples/cloudflare-kv-free-daily-quota.json` to check a separate limit for each UTC day. Provide one scope, a whole-day UTC analysis window, and one limit per meter. For each disjoint cohort, give the exact count and the half-open window in which those operations happened or are projected. Overlapping time windows are allowed when the counts cover different operations. Mark coverage partial if other operations may be missing. [Runnable example](../examples/cloudflare-kv-free-daily-quota.json)

`within` means every allocation fits. `exceeds` means every allocation breaks the limit on at least one day. Its witness gives an interval whose contained operations exceed the combined capacity for those days. `allocation-dependent` means the actual breakdown could change the answer. `unresolved` indicates incomplete coverage without a demonstrated breach. This command reports an analysis result and leaves admission to the provider or an application guard. [Runtime guardrails](runtime.md)

`minimum_unplaced` is the smallest count that must be moved outside the submitted windows or reduced in any feasible allocation. The disjoint `excess_windows` explain that minimum. With partial coverage the lower bound still applies, and the upper bound is unknown. Actual rejected operations can be higher. Check which operations can move and preserve deadlines before using the result to plan a change.
