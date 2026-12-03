# Evidence-backed improvement

Read this for ongoing optimisation or repeated investigations. For an ordinary audit, use the relevant provider or model reference.

1. Retrieve prior lessons with `python3 <skill-dir>/scripts/rsi.py retrieve caching bandwidth --limit 3 --compact`, substituting the relevant tags. Add `--status rejected` when looking for failed approaches. Review each lesson's evidence and conditions.
2. Establish the affected operation, scope, unit, baseline demand and bills or proxies. Include shifted costs, such as an origin read replaced by a cache lookup, in the same scope. When an important input is missing, measure it or bound it.
3. State a testable hypothesis and freeze the inputs, workload distribution and quality requirements before editing. Compare unchanged demand and preserve correctness, freshness, accessibility, legitimate access, latency and security. Use comparable warm, cold and failure cases where relevant.
4. Run the cheapest credible local comparison. Record effective work, output correctness, runtime and any paid units or tokens you actually measured. Apply the frozen gate, report failures and revert the isolated candidate if it fails.
5. Keep useful findings with their conditions. Use reported overhead and the net-value check before repeating the experiment. Read the repository [improvement history](../docs/rsi.md) when maintaining Frugal itself.

When continuing work on Frugal, use `python3 scripts/rsi.py lookup decision <id>` or `lookup lesson <id>` to recover a known entry. The report includes the historical commit if it finds the entry in local Git. An unavailable result leaves the possibility of older or incomplete history. Use `--history-limit` to change the default 64-file-revision limit, up to 256. The four MiB snapshot limit still applies.

To discover an older lesson by topic, run `python3 scripts/rsi.py retrieve r2 --archived --status validated --history-limit 64 --limit 2 --lesson-bytes 1800`. The results include the latest known historical commit per lesson. Active IDs stay in ordinary retrieval. A newer rejection stays excluded from a validated-only search. Archive search defaults to 32 local file revisions and stops at the revision limit, at four MiB of snapshot data, or at unreadable history. Inspect the evidence and current provider behavior before applying historical advice. [Archive search evidence](../rsi/evidence/bounded-archived-lesson-search.json)

When retrieving from a saved scan or trace, Frugal prioritizes product-specific evidence and checks a lesson's `requires_evidence_topics` if present. A topic you explicitly pass can provide that context. Static matches still need deployment and billing review. [Retrieval evidence](../rsi/evidence/guided-metered-product-lesson-scope.json)

Add `--lesson-bytes 1600` when you need a strict byte cap on the standalone JSON lesson list, alongside the count cap. Frugal skips a lesson that would exceed the cap and considers the next ranked choice. Omitted batch lessons have no route mapping. The cap covers the list's ASCII JSON representation without its trailing newline. Report metadata and agent token usage are separate. [Byte budgeting evidence](../rsi/evidence/bounded-serialized-lesson-context.json)

Use `--compact` for one-line JSON when passing scan or retrieval output to an agent or another command. Retrieval selects the same lessons and applies the existing formatted-byte cap. Combine `scan --compact` with `--brief` to bound findings as well as remove formatting overhead. [Local tokenizer comparison](../rsi/evidence/compact-context-cli-json.json)

For a financial comparison, `python3 <skill-dir>/scripts/rsi.py value comparison.json` takes a version 1 document with `kind` (measured or projected), one `currency`, a common `scope` and `period`, and `baseline` and `candidate` intervals with `low` and `high`. In `overhead`, supply intervals or null for `operating`, `experiment`, `implementation`, and `maintenance`. Convert all four to the stated time horizon and avoid double counting. If you only measured resource units, keep the monetary inputs null until you can price them. Net value is indeterminate when required amounts are unknown.

When both costs depend on the same traffic or pricing assumptions, use `scenarios` in place of the three top-level cost fields. Give each of up to 20 named scenarios its own `baseline`, `candidate`, and `overhead` for matched demand. Frugal calculates each pair before taking the overall range. Positive net value requires a positive lower bound in every supplied scenario. Unknown costs and mixed results leave the overall decision open. Include credible quiet and peak workloads and keep products and quality comparable within each pair. [Example](../examples/paired-net-value.json)

With an existing scan or trace JSON file, use `retrieve --from-scan report.json --limit 3`. This selects topics from recognized provider and rule codes and reads only the saved report and memory. Add manual tags when the project context calls for them.

A trace covering multiple routes supplies one combined set of topics and one shared lesson limit. Use individual trace reports when each route needs a separate investigation.

For the first choice per route, use `retrieve --from-scan batch-trace.json --per-trace --limit 3`. Frugal applies the individual ranking, includes each selected lesson body once, and maps trace paths to lesson IDs under `trace_lessons`. With a byte cap, Frugal selects the bundle that covers the most first-choice routes within both limits. It keeps its usual ranking when that bundle already reaches the same coverage. A null assignment means a route had no matching lesson or its first choice was outside the limit. Keep the report local if its paths are private.

Some lessons list `requires_trace_topics` when their advice depends on a specific signal. Individually scoped retrieval requires at least one of those topics from the route evidence or your explicit tags. A generic hosting signal alone cannot select trigger-specific advice. A plain tag search remains available when you are investigating evidence beyond the trace.

Structured cron and static schedule entries select scheduling topics even when the target is unresolved. SDK signals provide a separate clue. A narrow scheduled route trace prioritizes the matching lesson. For a whole-repository report, add `scheduling` to focus on jobs when other signals are present. Results include evidence links and exclude source literals.
