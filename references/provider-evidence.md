# Evidence collection and provider extensions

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

Use `reconcile-usage manifest.json --measurement` to turn the resolved counts and ranges into input for `frugal check --kind measured`. The snapshot has partial billing coverage and retains null for unavailable or conflicting readings. Optional top-level `workload`, `workload_sha256` and `output_sha256` fields describe the entire replay, as specified in the [measured policy format](policy.md). Keep the ordinary reconciliation report when you need source attribution and exclusions.

## Trace a particular route

A full inventory can connect legacy Vercel `crons` in `vercel.json` to direct Next.js route handlers or API files in the same deployment root. The report counts configured, linked and unresolved declarations. A linked trace lists the file under `scheduled_by`. Confirm deployed routing and the HTTP handler, especially if the project changes routing, uses dynamic paths or has an incomplete scan. [Vercel cron configuration](https://vercel.com/docs/project-configuration/vercel-json#crons) · [Next.js route handlers](https://nextjs.org/docs/app/getting-started/route-handlers)

Pass up to 16 distinct paths to one `trace` command when they share a repository. Frugal scans the repository once and returns a `traces` map with one ordinary report per path. Depth and file limits apply to each trace.

Static Vercel Schedules beta declarations are reported separately under `vercel_schedules`. Frugal traces direct HTTP paths and can suggest a private function source when the build identifier maps to a local `api/` file with a sole `schedule/v1beta` trigger in the config. Confirm the actual build output. Queue declarations and the SDK import are evidence to investigate separately. The static report gives no run frequency, cost, queue consumer attribution or live schedule status. [Vercel Schedules configuration](https://vercel.com/docs/schedules/configuration)

`python3 scripts/frugal.py trace <repo> <relative-route-file>` follows import paths known to the scanner and reports one evidence chain per possible service, plus ranked findings. Paths cover supported JavaScript imports and aliases and explicit Python relative imports. Use `--max-depth` and `--max-files` to bound the trace. Verify the actual request path, provider account, and metered usage before attributing spend.

Use `python3 scripts/frugal.py impact <repo> --base <ref>` to find entrypoints that import changed files directly or indirectly. Use `via` to inspect a route-to-change chain. Check `unmapped_sources`, `review_reasons`, and omitted or truncated entries before narrowing the test scope. Deleted paths and unresolved imports can hide affected entrypoints.
