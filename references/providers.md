# Providers and evidence collection

Repository discovery reports configurations, SDK dependencies and imports, and selected environment variable references. A Vercel link is detected by file presence without reading metadata. A generic Postgres driver cannot identify its host. A configured service might be development-only. Confirm deployment, plan, account, regional scope, billing cycle, and meter definitions separately.

| Provider | Catalog coverage | Read-only evidence |
| --- | --- | --- |
| Vercel | Hobby allowances for origin, CDN, function invocations, CPU, and memory. Pro single-seat example for selected `iad1` meters and usage credit. | Billing Usage for plan totals and allowances. CLI `usage --json` or newer `billing usage --json`. Use `metrics` and project/production filters for attribution. [Usage](https://vercel.com/docs/cli/usage) · [Observability](https://vercel.com/docs/observability) |
| Supabase | Free and Pro cached/uncached egress; Pro subscription fee. Compute, compute credits and add-ons need overrides. | Settings → Usage for org totals and project breakdowns. Use official read-only metrics available to your role. Treat computed SQL row sizes as local proxies. Separate PostgREST, pooler, and storage counters from invoiced buckets. [Egress](https://supabase.com/docs/guides/platform/manage-your-usage/egress) · [API](https://supabase.com/docs/reference/api/introduction) |
| Cloudflare | Workers Paid Standard requests, CPU, and D1 read/write rows. Storage, logs, queues and R2 require overrides. Free Workers daily limits are outside the monthly catalog. | Dashboard billing for invoiced usage. Use scoped API tokens for GraphQL analytics and confirm whether counters are sampled or estimated. CPU percentiles cannot be summed into total CPU. [Analytics API](https://developers.cloudflare.com/analytics/graphql-api/) |
| Other integrations | Discovery signals for selected AI APIs, external auth, storage, jobs, caches and Postgres. | Reconcile reviewed text token counts or import a normalized measurement. Use a custom profile for prices. |

## Vercel collection

Use an existing authenticated CLI with read permission. Verify the linked project and use explicit timestamps for incident comparisons. Use `vercel metrics schema <metric>` to check required aggregation and dimensions. Example of an ungrouped export:

```sh
vercel metrics vercel.function_invocation.fot_out_bytes -a sum \
  --prod --since 7d --json --non-interactive > origin.json
```

Use grouped queries separately to identify attributed routes and cache classes. Top-N groups do not replace ungrouped totals. Outbound function transfer excludes other products, and may differ from billed Fast Origin Transfer. Edge requests from Observability can differ from invoiced edge requests. Avoid mixing cycle totals with partial windows.

Prepare a version 1 envelope with `scope`, a reviewed `source`, `account`, optional `workload` and UTC `window`, and `exports`. Put each ungrouped CLI JSON object under its matching key `origin_gb`, `invocations`, `cpu_h`, or `edge_requests`. Retain only the numeric `summary` field from each export before committing or sharing. Empty summaries yield unknown. Run `python3 scripts/frugal.py import-vercel envelope.json`. An explicitly scoped read-only dashboard may be used to capture the same counters if a CLI is unavailable. [Sanitized Ambleout input](../benchmarks/fixtures/ambleout/vercel.json)

### Check how much ranked routes explain

Run `python3 scripts/frugal.py attribute-vercel examples/vercel-attribution.json` with reviewed exports for one additive meter. Run the total and route queries for the same project, environment, filters and exact UTC window. Verify with `metrics schema` that the metric supports the route dimension and needed aggregation. Use that single dimension and keep only its summary rows. The CLI limits grouped results and can rank by metric value. [Vercel Metrics CLI](https://vercel.com/docs/cli/metrics)

Use matching local aliases for `account`, `project` and `filter` in both exports. Replace route names with distinct opaque integers and keep the mapping private. A missing grouped value remains unknown. The report shows the sum of known groups and the observed amount they have yet to explain. It withholds shares if scopes differ or the grouped sum exceeds the total. Time buckets and provider remainder rows need separate normalization. This is partial Observability evidence even when every observed unit is attributed. [Local input example](../examples/vercel-attribution.json)

Run `python3 scripts/frugal.py compare-vercel-attribution comparison.json` to investigate a change over time. The version 1 comparison wraps two attribution inputs under `baseline` and `candidate`. Use the same route IDs and matching project, account, filters and environment in both. The candidate window must follow the baseline, and both must span the same duration.

For a route absent from either ranked list, the report allows any amount from zero to that window's known unattributed total. With no independent total, the upper bound remains unknown. Results use native bytes, milliseconds or counts. A route gets an increased or decreased label only when its range establishes the direction. Routes share the unattributed total, so individual upper bounds cannot be added. Changes in traffic mix, deployments and other factors need separate evidence before attributing a cause.

If you independently verify an exact totals-only query ordered by the selected metric value in descending order, you can add `"selection": {"mode": "exact-value-descending", "limit": 10}` inside its `grouped` export. Keep the original row order. A filled, numeric and correctly ordered list supplies an additional bound for omitted routes, even if the independent total is unavailable. The tool takes the tighter bound when the total is available. Count-based rankings, approximate rankings, partial buckets, unknown values and unfilled lists cannot supply that bound. The metadata is your assertion about the query. [Vercel query fields and ordering](https://vercel.com/docs/cli/metrics#query-fields)

For a traffic-adjusted comparison, add a top-level `reference_requests` object with `baseline` and `candidate` ungrouped exports. Use `vercel.request.count` and the same scope fields and exact UTC windows as the corresponding resource exports. Each `summary` contains one `{"vercel_request_count_count": 1000}` row with the independently observed count. Use a scope compatible across both metrics. [Vercel request metrics](https://vercel.com/docs/cli/metrics#requests)

The optional `traffic_adjusted` report gives each route's change in usage per 1,000 observed project requests alongside the gross change. It carries through omitted-route bounds. Missing, zero or mismatched request counts leave the adjusted comparison unknown. Bounds round outward and directions use exact comparisons, so an endpoint can display as zero at very small differences. This rate uses project traffic as its denominator. Check route mix, cache behavior and deployment history before inferring a cause. [Validation fixtures](../benchmarks/rsi_traffic_attribution.py)

## Cloudflare Workers Analytics

Use a reviewed, single-account `workersInvocationsAdaptive` GraphQL summary that requests `sum { requests errors subrequests }` without dimension fields. Add it as `response` in a version 1 envelope with non-sensitive `account` and `scope` aliases and the queried UTC `window`. Run `python3 scripts/frugal.py import-cloudflare envelope.json`. This command reads a local file. Counts go under `estimates`, while billed requests and total CPU remain unknown. Adaptive sampling can yield different counts across queries, and CPU percentiles cannot determine total CPU time. [GraphQL response format](https://developers.cloudflare.com/analytics/graphql-api/tutorials/querying-workers-metrics/) · [Single-worker summary example](https://developers.cloudflare.com/cloudflare-for-platforms/workers-for-platforms/configuration/observability/) · [Sampling](https://developers.cloudflare.com/analytics/graphql-api/sampling/) · [Workers pricing meters](https://developers.cloudflare.com/workers/platform/pricing/)

For other exports, normalize one `usage` map as documented in [policy](policy.md). Write separate cumulative snapshots in [forecast format](model.md#billing-cycle-forecast) for complete-day projections. Diagnose static code and offline exports with local tools.

## Review text inference token usage

Run `python3 scripts/frugal.py import-token-usage examples/token-usage.json` with a reviewed summary for one model, billing rate class, and time window. Use local aliases in `account`, `scope`, `source`, and optional `workload`. Keep prompts, credentials and identifiers from individual requests out of the envelope.

Use `"input_accounting": "total"` when the reported input includes cache reads and writes. Use `"input_accounting": "uncached"` when ordinary input is reported separately. Review the exact response or export definition before mapping the counts. The import treats reasoning counts as a subset of output and exposes them as diagnostics. [Inclusive input example](https://developers.openai.com/api/docs/guides/prompt-caching) · [Output accounting](https://developers.openai.com/api/docs/guides/reasoning) · [Exclusive input example](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)

Supply separate `cache_write_buckets` when write rates differ. With that option, usage includes the named buckets and keeps the aggregate as a diagnostic. The parts must exhaust the same aggregate. An unknown bucket can be recovered from a known total when arithmetic gives a unique answer. Use `null` for unavailable counters and zero when the source confirms no use. The result is a partial measured snapshot suitable for token limits. Price the disjoint meters with your model and rate-class override. Reconcile invoices, tool costs, media charges and rate changes separately. [Example input](../examples/token-usage.json)

## Supabase dashboard egress

For a static projection review, Frugal can detect empty `.select()` calls on read and common mutation chains when it can follow a direct SDK client in the same file. Module-level `const` bindings from supported named SDK imports or aliases provide the evidence. Dynamic clients, wrappers and complex syntax need separate review. Match columns to consumers and measure response bytes under the same rows and permissions. [Select API](https://supabase.com/docs/reference/javascript/select) · [Mutation response API](https://supabase.com/docs/reference/javascript/using-modifiers-select)

An unambiguous literal `head: true` on a detected read leaves out the row body. Frugal keeps the wide-row signal for dynamic options and selected mutation responses. Check database work separately for count-only queries. [Read builder](https://github.com/supabase/supabase-js/blob/master/packages/core/postgrest-js/src/PostgrestQueryBuilder.ts) · [Mutation response builder](https://github.com/supabase/supabase-js/blob/master/packages/core/postgrest-js/src/PostgrestTransformBuilder.ts)

A literal projection such as `id, related(*)` can pull full rows from each embedded relation. Frugal flags supported static forms and keeps narrow, empty and aggregate projections separate. Measure both parent and child counts with the same permissions, since the extra bytes grow with how often related rows appear in the response. [Resource embedding](https://docs.postgrest.org/en/stable/references/api/resource_embedding.html) · [Aggregate options](https://docs.postgrest.org/en/stable/references/api/aggregate_functions.html)

Frugal also flags a literal `count: 'exact'` on a supported read, separately from row-body transfer. Check the plan and the number of rows examined before changing behavior. Planned counts use database statistics and can drift as data changes. Keep exact values when pagination or other consumers require them. [PostgREST count modes](https://docs.postgrest.org/en/stable/references/api/pagination_count.html#counting) · [Local PostgreSQL evidence](../rsi/evidence/supabase-exact-count-cost-signal.json)

The Usage dashboard's total egress includes cached traffic. Its separate cached value must be subtracted when estimating uncached usage. Use the same organization, project or branch and the same time range for both readings. Dashboard totals may lag, and invoice quantities should be checked separately. [Supabase usage definitions](https://supabase.com/docs/guides/platform/manage-your-usage/egress) · [Billing scope](https://supabase.com/kb/troubleshooting/understanding-the-usage-summary-on-the-dashboard-D7Gnle)

Run `python3 scripts/frugal.py import-supabase envelope.json` on a reviewed transcription. Use the reconciliation format below with an extra `account` alias and no `required` field. Record `account/total_egress_gb` and `account/cached_egress_gb` in `GB` as `observability`. The command keeps the original readings under `reported` and puts the split under `estimates`. If the cached value is missing or incompatible, uncached usage stays unknown. Keep a separate billing source for gating actual cost.

## PostgreSQL query plan evidence

Run `python3 scripts/frugal.py import-postgres-plan examples/postgres-plan.json` on a version 1 envelope with a reviewed `scope`, `source` and one PostgreSQL JSON statement plan under `explain`. Keep the raw capture private. Frugal reads the file locally and reports only allowlisted counters and scan types. Use an existing reviewed capture. PostgreSQL executes the statement when collecting `EXPLAIN ANALYZE`. [PostgreSQL EXPLAIN guide](https://www.postgresql.org/docs/current/using-explain.html)

Planned output rows are estimates. For supported executed scan nodes, the row-visit proxy combines emitted rows and filter or recheck rejects with the reported loop count. Per-loop averages may have been rounded. The root's buffer counts already include descendants. Unsupported scans and missing observations can leave the aggregate unknown. Use these counts to compare matched workloads and confirm product behavior separately. Provider charges, network transfer and index maintenance need their own evidence. [Local plan evidence](../rsi/evidence/postgres-execution-plan-evidence.json)

Add `--measurement` to export an executed plan as a partial measured snapshot for `frugal check --kind measured`. Available metrics are `postgres/scan_row_visits_proxy`, `postgres/query_output_rows_proxy` and `postgres/shared_block_reads` in `count`, and `postgres/execution_ms` in `ms`. Supply the same reviewed `workload` alias for baseline and candidate. Optional `window` and `output_sha256` follow the [policy format](policy.md). Capture the fingerprint from the actual application response under a known test contract. The number of result rows alone cannot prove equivalent output.

When an executed capture includes root write-ahead log (WAL) counters, the summary includes `execution_wal`. Measured exports include `postgres/wal_bytes` in `bytes`, and `postgres/wal_records` and `postgres/wal_full_page_images` in `count`. These count log data generated during the measured execution node. Keep checkpoints and data comparable. Provider charges, commit and flush behavior, and log data outside the root need separate evidence. Capture writes only in a disposable or explicitly approved environment. [PostgreSQL EXPLAIN options](https://www.postgresql.org/docs/current/sql-explain.html)

## Add or update a provider

1. Add config or SDK signals in `engine/providers.py` and a positive and negative fixture. Keep the detector evidentiary.
2. Add a sourced profile in `pricing/catalog.json` with explicit units, rate denominators, eligibility, retrieval date and freshness. Use a separate profile for a materially different plan or region. Verify caps, marginal tier boundaries, and the accounting level before naming meters. Increment the catalog revision and test known official examples.
3. Normalize supported numeric counters from an export. Reject ambiguous groupings, unknown unit conversions, and missing values. Include a fixture that exercises the real response schema without identifiers, request URLs, headers or secrets.
4. Document known gaps. For custom or negotiated prices, use `--pricing` with the complete profile under its key. Check rates against your contract. Quote values in one declared currency with any FX conversion performed and dated outside Frugal.


## Reconcile measurements before pricing

Run `python3 scripts/frugal.py reconcile-usage manifest.json` for a version 1 evidence manifest. Set `scope`, a `window` with UTC `start` and `end` timestamps including seconds and a final `Z`, and a `required` mapping from meter to `unit` and `kind` (`billing` or `observability`). In `snapshots`, list each source's unique `id`, `scope`, `window`, `kind`, and `usage` mapping of meter to `unit` and `value`. Use null for missing values.

An exact, uniquely usable source resolves each required meter. Multiple usable sources cause a conflict, even when their values agree. Missing or incompatible evidence stays unknown with reasons where available. Complete coverage applies only to the requested inventory. Check provenance and tariff applicability separately.

For an additive counter, set `"aggregation": "sum"` on its required meter and `"complete": true` on each finalized fragment. The fragments must have the same scope, evidence kind, and unit, and cover the entire requested interval without gaps or overlaps. Keep the default `exact` mode for cumulative snapshots, peaks, and unique counts.

Use `"aggregation": "intervals"` for finalized windows that may overlap and contain the same nonnegative additive counter. Each source window must fall within the requested period. Frugal treats the readings as constraints on cumulative use. A unique compatible total returns `matched`. A range returns `bounded` with `value: null`, and a gap may leave the upper bound unknown. Contradictory windows return `conflict`. Ensure the source quantities use identical filters and window semantics. [Runnable manifest](../examples/overlapping-usage.json) · [Difference constraints](https://ocw.mit.edu/courses/6-046j-introduction-to-algorithms-sma-5503-fall-2005/resources/lecture-18-shortest-paths-ii-bellman-ford-linear-programming-difference-constraints/) · [FOCUS charge period](https://focus.finops.org/docs/specification/v1-3/columns/charge-period-end/)

An interval requirement can specify `context_window`, a wider UTC window enclosing the target. Use it when enclosing, crossing or adjacent exports describe the same additive meter and scope. For example, a wider report of 80 requests and measured totals of 10 before the target and 20 after it imply 50 inside the target. Frugal retains source totals as given. Sources entirely outside the target can help interpret an enclosing report, and by themselves leave the target unavailable.

For another reading, add a `candidate_windows` map to an interval requirement. Give each of 1–16 available windows a local ID, a UTC `window`, and reviewed nonnegative `effort` in one comparable unit. The report lists `identifying_windows` by effort and gives `coefficient` and `offset` for each. Multiply the new reading by its coefficient and add the offset to get the target total. For overlapping totals of 30 and 50, Frugal can identify the shared window and the calculation `80 − overlap`. Each suggestion follows directly from the reported equalities. A report can sometimes narrow the range even when it cannot determine the total. [Comparison evidence](../rsi/evidence/identifying-meter-export-window.json)

Set `max_new_windows` on the same requirement to compare combinations, up to the specified number of windows. A `measurement_plan` gives the least total reviewed effort, then favours fewer windows on ties. Multiply each new reading by its term's coefficient and add the plan offset. Compare independent collection windows with the full-period option when available. Keep the returned timestamps and totals under the same finalized meter definition. [Multi-window evidence](../rsi/evidence/least-effort-meter-measurement-plan.json)

Use `reconcile-usage manifest.json --measurement` to turn the resolved counts and ranges into input for `frugal check --kind measured`. The snapshot has partial billing coverage and retains null for unavailable or conflicting readings. An optional `workload` alias and `output_sha256` map follow the [measured policy format](policy.md). Keep the ordinary reconciliation report when you need source attribution and exclusions.

## Trace a particular route

A full inventory can connect legacy Vercel `crons` in `vercel.json` to direct Next.js route handlers or API files in the same deployment root. The report counts configured, linked and unresolved declarations. A linked trace lists the file under `scheduled_by`. Confirm deployed routing and the HTTP handler, especially if the project changes routing, uses dynamic paths or has an incomplete scan. [Vercel cron configuration](https://vercel.com/docs/project-configuration/vercel-json#crons) · [Next.js route handlers](https://nextjs.org/docs/app/getting-started/route-handlers)

Pass up to 16 distinct paths to one `trace` command when they share a repository. Frugal scans the repository once and returns a `traces` map with one ordinary report per path. Depth and file limits apply to each trace.

Static Vercel Schedules beta declarations are reported separately under `vercel_schedules`. Frugal traces direct HTTP paths and can suggest a private function source when the build identifier maps to a local `api/` file with a sole `schedule/v1beta` trigger in the config. Confirm the actual build output. Queue declarations and the SDK import are evidence to investigate separately. The static report gives no run frequency, cost, queue consumer attribution or live schedule status. [Vercel Schedules configuration](https://vercel.com/docs/schedules/configuration)

`python3 scripts/frugal.py trace <repo> <relative-route-file>` follows import paths known to the scanner and reports one evidence chain per possible service, plus ranked findings. Paths cover supported JavaScript imports and aliases and explicit Python relative imports. Use `--max-depth` and `--max-files` to bound the trace. Verify the actual request path, provider account, and metered usage before attributing spend.

Use `python3 scripts/frugal.py impact <repo> --base <ref>` to find entrypoints that import changed files directly or indirectly. Use `via` to inspect a route-to-change chain. Check `unmapped_sources`, `review_reasons`, and omitted or truncated entries before narrowing the test scope. Deleted paths and unresolved imports can hide affected entrypoints.
