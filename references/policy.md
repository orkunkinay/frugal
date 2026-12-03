# Financial regression policy

Frugal uses versioned JSON (`frugal.json`) to avoid an additional parser. See the [example policy](../examples/frugal.json). A policy contains `version: 1`, `scope`, optional `workload`, and `constraints`. Each rule contains `id`, `metric`, `unit`, `op`, and `limit`. Use monetary code `USD`, `GBP`, etc. as the unit for the special metric `cost`.

- `max` and `min` enforce absolute bounds. `reserve` on a maximum reduces its available headroom.
- An absolute measured usage rule can set `"allow_bounded": true` and consume an interval from the snapshot's `usage_bounds`. Each interval names a meter with a declared unit and null exact value in `usage`, and supplies `low` and `high` in the same unit. Use a null `high` when the upper endpoint is unavailable. The rule passes only if every feasible value passes or is covered by the active exception. It reports a violation only if every value violates. Ambiguous bounds stay unknown and block the check. Monetary, per-unit and growth rules still require their respective exact inputs.
- `max_growth_percent` and `max_increase` require a comparable baseline and workload ID. Use absolute growth for a meaningful increase from zero.
- Optional `match` maps demand metrics to units, for example `"match": {"requests": "count"}`. Regression checks fail when a selected counter differs, is missing, or uses another unit. Absolute checks still evaluate on their own. Pick demand measures your implementation should preserve.
- For measured regressions, `"match_partition": {"total": "requests", "unit": "count", "classes": ["browse", "filtered"]}` requires a complete, disjoint breakdown of the same incoming workload. The 1–15 class counters must be whole numbers, sum to the separately recorded total on each side, and agree across both measurements. Classify incoming work, such as request shape. A cache hit or another outcome can change because of the optimization. Missing or inconsistent class evidence blocks the regression rule while absolute caps still evaluate. [Reproducible checks](../benchmarks/rsi_workload_partition.py)
- For measured regressions, `"match_window": "duration"` requires equal spans and `"match_window": "exact"` requires the same start and end. Add a `window` to each snapshot with UTC `start` and `end` timestamps including seconds and a final `Z`. Missing or mismatched windows fail the regression check. Demand and quality still require their own checks.
- For measured regressions, `"match_workload_digest": true` requires matching `workload_sha256` values in both snapshots. Provide a lowercase SHA-256 digest or `null` when unavailable. A missing or different digest blocks regression rules even with a numeric exception. Absolute limits still evaluate, and the report shows the match status without copying the digest. [Reproducible checks](../benchmarks/rsi_workload_digest.py)
- For measured replays, `"match_outputs": ["responses"]` requires the same named SHA-256 digest in both snapshots. Supply up to 16 named digests in each snapshot's `output_sha256` map, using lowercase hex or `null` for unavailable evidence. A missing or different required digest fails the release check even when all numeric limits pass or have exceptions. The report shows the match status without copying digests.
- `per` with {metric, unit} defines a per-session, per-operation or per-byte threshold. A missing or zero denominator fails the check.
- `exceptions` keyed by rule ID can allow a bounded violation with `bound`, `reason`, `approval` (a review-record reference), and inclusive `expires` date. Exceptions cannot replace missing evidence. Configure your repository to require a human reviewer for exceptions.

Frugal compares recorded quantities to ratios, growth limits, reserves and exception bounds before rounding for display. A `violation` can therefore appear next to a displayed number equal to the limit.

A version 1 measured snapshot has `scope`, `workload`, `source`, `usage` (keys map to {unit, value}), and optional `coverage` and `cost` ({currency, value}). Use `coverage: "complete"` for an invoice covering the entire declared scope. Generated Vercel Observability snapshots use partial coverage. A projected check takes a workload file and uses the named scenario. Both candidate and baseline must use the same evidence kind, scope and workload. Keep test seeds, traffic mix, geography, cache warm state, window length and allowed implementation changes comparable. A shared workload identifier is a caller assertion.

A projected check on usage quantities can run without a price catalogue, including for a plan that Frugal cannot price. Rules that use `cost` as the metric or denominator still need pricing. Supply `--pricing` to apply and validate an explicit set of overrides.

Create output digests in a trusted application test for the same workload ID and deterministic output contract. Compare the ordered responses or stable observable state that the change must preserve. Confirm freshness, permissions and other behaviors with separate assertions wherever the fingerprint does not cover them. Keep private replay artifacts in the application's trusted test environment.

Create workload digests from a canonical manifest of the inputs actually exercised by the trusted test, using the same format for both runs. Include order, safe request identifiers, parameters, traffic pacing or setup where relevant. Use synthetic or explicitly reviewed inputs. Keep raw user data and credentials out of the manifest. Check workload coverage and correctness separately because a digest only compares the contents represented in the manifest.

For a PostgreSQL query replay, export each executed plan with `import-postgres-plan --measurement`. For example, a `max_increase` of zero on `postgres/scan_row_visits_proxy` with unit `count` checks for higher approximate scan work. Add `match_outputs` for independently fingerprinted result values. Test write costs and latency separately and keep the replay environment comparable. [Export format](providers-postgres.md)

For write replays with WAL instrumentation, check `postgres/wal_bytes` with unit `bytes` against a matched baseline. This captures extra log generation even when the stored result is identical. If your acceptance also depends on an index's size or long-term maintenance, measure those with a separate workload.

For telemetry changes, compare emitted bytes while checking response and required diagnostic fingerprints independently. The example replays the same incoming workload and preserves request summaries, identified failure details, and audit records while reducing optional log output. Choose a trusted collector at the relevant measurement stage. A valid result still depends on the collector reporting uncompressed ingestion and network transfer as distinct measurements. [Example policy](../examples/telemetry-policy.json) · [Measured fixture](../rsi/evidence/measured-telemetry-quality-policy.json)

```sh
python3 scripts/frugal.py scan . --base origin/main
python3 scripts/frugal.py check frugal.json candidate.json --kind measured --baseline baseline.json
python3 scripts/frugal.py check frugal.json model.json --kind projected --scenario worst
python3 scripts/frugal.py check examples/telemetry-policy.json examples/telemetry-candidate.json --kind measured --baseline examples/telemetry-baseline.json
```

For saved usage exports, create the candidate directly with `python3 scripts/frugal.py reconcile-usage manifest.json --measurement > candidate.json`. Rules can check exact observations or opt in to bounded usage. Keep a separate invoice snapshot for monetary checks.

Exit codes are 0 for pass, 1 for policy failure or required unknown data, and 2 for invalid input. Scan findings do not fail builds. Use static diff analysis to focus measurements and inspect changes excluded by scope. Increase coverage with a k6, Playwright or application integration replay that emits bounded counters to a snapshot. Keep policy results in CI logs or a restricted artifact. Reconcile observed charges with provider billing separately. [k6 thresholds](https://grafana.com/docs/k6/latest/using-k6/thresholds/)

For an optional deployment gate, add the measured and projected commands in a job before the deploy job. Make deployment depend on that job or require its status check. Pin the trusted Frugal version, protect the runner, baseline and policy with review, and keep production credentials away from untrusted pull requests. [Frugal CI example](../.github/workflows/test.yml)
