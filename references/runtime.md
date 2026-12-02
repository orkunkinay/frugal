# Runtime budget integration

Frugal generates a Python module tailored to the configured app operations. It requires a durable shared ledger if multiple workers serve the same budget. A single host can use SQLite on local disk. Separate hosts can use the same existing PostgreSQL primary. Account for ledger calls and traffic that reaches infrastructure before admission. On serverless or edge, prefer early native admission and caching when they avoid an extra compute or database hop. [Cloudflare storage trade-offs](https://developers.cloudflare.com/workers/platform/storage-options/) · [Vercel Spend Management](https://vercel.com/docs/spend-management)

## Generate and connect

Use [the guard configuration](../examples/guard.json). A cycle has explicit inclusive `start` and exclusive `end` in Unix seconds. Pick integer units such as bytes, milliseconds, tokens or micro-units of currency. Set conservative upper bounds for each named operation and fallback. Treat operation estimates as public configuration. Do not put secrets in the generator input.

```sh
python3 scripts/frugal.py generate-guard examples/guard.json ./app_budget.py
```

The generator writes a new file and refuses overwrites. The order of alternatives matters. Optional work can spend up to a configured initial burst plus a growing fraction of the rest of its allowance. Essential fallback can consume the reserve while staying within the full limit. An action can have an optional in-flight cap. The governor checks every positive cost dimension before admitting. Protect administrative and security paths independently.

For SQLite, configure `Governor("/private/app-state/frugal.sqlite")` on a reliable local disk. All local workers must use the same path. For distributed Python workers, pass `Governor(connect=connection_factory)` with a Psycopg 3-compatible UTF-8 factory returning a fresh connection or pool context with autocommit disabled and tuple rows. Configure a connection timeout and fixed trusted schema. Bootstrap the ledger with a migration role by constructing the governor once there. Runtime may then use `initialize=False` and a role with only `SELECT`, `INSERT`, and `UPDATE` for the ledger tables. The factory should use credentials already held by the application. The reference implementation serializes transactions per database with an advisory lock, uses database time for admission and enables synchronous commit. Test lock contention and retry behavior for the actual traffic. Failover safety depends on committed writes surviving promotion to the replacement primary. [PostgreSQL locking](https://www.postgresql.org/docs/current/explicit-locking.html) · [Psycopg transactions](https://www.psycopg.org/psycopg3/docs/basic/transactions.html)

## Wire a guarded path

1. Serve trivially safe cache hits upstream where possible. Identify the billed work and a lower-cost result with explicit staleness and correctness bounds.
2. Call `admit(operation, stable_id)` before starting any guarded work. Execute only when status is `admitted`, and execute the named `action`. A status of `duplicate` never grants execution. Read your own durable result record if it exists. A timeout or unknown commit result requires checking the same key before any retry. On store failure, fall back to a safe upstream result or defer optional work.
3. After work or a known partial failure, use `settle(receipt, actual)` for all dimensions. Only refund units when usage is known. Exceeding a reservation freezes the cycle, and later settlements still record consumption. Keep receipts internal.
4. Preserve a stable idempotency key through queue retries. Persist the requested job and its phase independently. Use a transactional outbox or upstream idempotency token to apply effects safely. A deferred job keeps its key and is safe to present again. Use bounded jitter, an attempt limit, and a dead-letter queue. For a crash after admission, reconcile effects before replay. A lost receipt leaves the conservative reservation in place. Assign a new key to a reconciled new attempt only if the previous effect is provably absent or idempotent. Frugal does not provide exactly-once effects or its own queue.

For optional work whose deadline allows it, pass `retry_hint=True` to `admit`. A deferred decision may include `retry_at` as Unix seconds, calculated from current ledger totals and the pacing policy. Recheck admission when the job wakes. Charges, settlements, and competing work may move the actual time. Operations with an essential alternative or a concurrency cap receive no pacing hint.

An already-ready background worker can call `admit_batch([(operation, key), ...], retry_hint=True)` for 1–32 jobs. The ledger evaluates each item in order, including duplicates, fallbacks and current cycle checks. All new reservations commit together, and a ledger error rolls them back together. Dispatch only after the call returns and only for admitted items. Keep groups small enough for your lock latency and job deadlines. After an uncertain commit, recheck the same keys and reconcile durable job state before retrying effects.

Admission batches read existing keys together under the ledger lock. Later items see reservations made earlier in the same transaction. A deferred item can still be retried in the group because it creates no reservation. Verify round-trip behavior and lock latency against the database your workers use. [Local SQLite and PostgreSQL results](../rsi/evidence/batched-admission-history-lookup.json)

One insert records the new reservations before the cycle total commits. The batch still evaluates fallback choices and per-action in-flight limits in order. A failed transaction discards the entire group so the worker can safely check the same keys after reconnecting. [Reservation write evidence](../rsi/evidence/grouped-admission-reservation-writes.json)

Run `python3 scripts/frugal.py replay-batches examples/batch-trace.json` to compare immediate handoff with limited waiting for more jobs. Use a version 1 `batch_size` and `jobs` ordered by ready time. Each row contains elapsed ready milliseconds and the maximum additional grouping wait for that job. The replay reports group counts and added delay for one compatible FIFO queue. Reserve time for actual database service and work before setting those limits. [Local trace evidence](../rsi/evidence/deadline-aware-ledger-batch-replay.json) · [Example of size- and time-based batching](https://kafka.apache.org/42/configuration/producer-configs/)

Add `target_groups` to find the smallest global wait that reaches at most that many batches. The search respects every original per-job limit. A target the trace cannot reach returns `unreachable`. The example reaches two groups with a 3 ms cap. Repeat the comparison with representative sparse and bursty periods before using a timer. [Wait-cap evidence](../rsi/evidence/minimum-batch-wait-cap.json)

For work that is already complete, use `settle_batch([(receipt, actual), ...])` with 1–32 receipts. Pass actual usage for every configured dimension. A retry with identical inputs is idempotent. An unknown receipt, a receipt from another cycle, or a conflicting actual rolls the whole group back. Settle known overruns promptly with `settle` when waiting for a group would delay a freeze. Keep the original receipts and usage until settlement is confirmed.

Settlement batches read the current cycle's receipts together under the ledger lock. Later repeats in a batch see the new actuals from earlier items. An individual overrun still freezes the ledger when another receipt refunds enough to lower the total. [Local settlement lookup evidence](../rsi/evidence/batched-settlement-receipt-lookup.json)

After validation, one database statement records any changed receipts. The receipt changes and cycle total commit together. A failure during either write rolls the group back. [Local grouped write evidence](../rsi/evidence/grouped-settlement-receipt-writes.json)

Separate production and test ledgers. Use `update_external` only for monotone usage demonstrably outside the local ledger, and leave headroom for late reports and outstanding work. An admitted action always charges its start window in the local ledger. Budget for any actual provider charges landing in another cycle, or drain near rollover. Register a non-overlapping next cycle while retaining the prior configuration to settle its receipts. A cycle config is immutable once registered. Keep old idempotency records at least as long as retries or replays are possible, and plan retention. The ledger grows with admissions.

An identical external observation keeps the same usage and freeze state without rewriting the ledger row. The observation still takes the transaction lock, and a decreasing amount is still rejected. [Local evidence](../rsi/evidence/repeat-external-budget-checkpoint.json)

## Validate, operate, and roll back

Measure the real operation's worst credible usage, measure lock contention and extra provider charges, and test stale cache bounds, recovery, cycle crossover, and provider-report delay before enabling. Deploy and modify production only with authorization. During rollout, stage the fallback path first and compare degradation and resource use under replay. Roll back by routing guarded work to the previously reviewed safe fallback or pausing optional queues. Preserve the ledger and reconcile in-flight operations before changing accounting or re-enabling work.

The deterministic invariant applies to reservations and previously observed disjoint usage on a consistent ledger, assuming all actual admitted work stays within estimates. An operation that exceeds its estimate can already have consumed resources when Frugal freezes admissions. Unseen traffic, billing lag, work before the guard, or unmetered infrastructure can still produce provider charges. Use independent provider alarms and escalate missing usage to an operator.
