# Frugal’s improvement loop

Frugal remembers which changes worked, when they worked, and which experiments failed. The loop is **observe → diagnose → hypothesise → experiment → evaluate → learn → improve → repeat**. It runs on demand from a local checkout. Use the saved state when you start another session.

## Baseline and design choices

At `c1081cb`, all 28 repository tests passed. The offline benchmark took 0.62 s wall time on the development Mac in one run, including 0.22 s of combined user and system CPU time. That suite covers labelled static findings, cold versus repeat demand, concurrent reservations, and the archived Ambleout replay. The detector's nine labelled findings say little about accuracy outside its small fixture set. The replay measures local HTTP outcomes with a simulated delivery network. Cloud invoices, distributed latency and agent token use remain open.

The key gaps were evidence about the cost of analysis itself, comparisons across traffic regimes, and a repeatable way to preserve failed trials. Scheduled investigations should keep database transfers, connection residency, cache operations, regeneration jobs, storage retention, logging, AI request and token charges, and plan floors in the same economic scope. A faster endpoint or a lower origin counter can still increase the total bill. For product growth, compare useful outcomes per unit of spend at the same quality and access. This complements existing infrastructure price and cost-allocation tooling. [FinOps unit economics](https://www.finops.org/framework/capabilities/unit-economics/) · [Representative, attributable experiments](https://sre.google/workbook/canarying-releases/)

## Results from the first three iterations

| Hypothesis | Controlled comparison | Decision |
| --- | --- | --- |
| A narrow review can avoid reading untouched files. | The three fixtures had identical ranked findings. Focus mode read 0–1 source files per workload versus 181. Local median scan times for JavaScript, mixed docs-only, and Python were 90.54 → 58.41 ms, 123.89 → 43.84 ms, and 179.01 → 36.54 ms. The first focused JavaScript samples were slower than the baseline. | Accepted as opt-in. The graph and provider inventory are partial. [Evidence](../rsi/evidence/diff-scan-focused.json) |
| A short forecast window can react to shifts without hurting other workloads. | A three-day mean eliminated a 600 MB error in each sustained shift. In a reverting surge it added 800 MB of error. It added 240 MB of error on the weekly fixture. | Rejected. Keep the existing default and test confirmed shifts separately. [Evidence](../rsi/evidence/forecast-short-window.json) |
| A short report preserves evidence needed for a first-pass review. | The top-three report kept the frozen finding order, identifying evidence and coverage fields. JSON sizes fell from 10,829 to 914 bytes, 6,651 to 848 bytes, and 113,442 to 818 bytes. | Accepted as opt-in. The output identifies omitted findings. It still uses the normal scanner; combine it with focus mode to reduce source reads. [Evidence](../rsi/evidence/context-brief.json) |

The frozen trials took approximately 3.09 s, 0.01 s, and 0.11 s respectively, including their workload evaluation. Timing samples are local and noisy. Reads and serialized bytes are resource or context proxies. The default skill went from 2,528 to 2,086 bytes. We did not measure assistant tokens, labour, overall development time, or monetary savings. The experiments used local tools, with no paid calls or infrastructure changes.

## Second round

| Hypothesis | Controlled comparison | Decision |
| --- | --- | --- |
| Three consistent outliers identify a lasting demand shift. | At 16 rolling forecast origins per workload, the rule cut cumulative three-day absolute error from 3,000 to 2,400 MB for both sustained increases and decreases. It raised error from 7,200 to 9,600 MB for a three-day spike. Stable, weekly, and single-spike errors were unchanged. | Rejected. The default stays in place. The same initial observations can precede a burst or a lasting change. [Rolling-origin method](https://otexts.com/fpp3/tscv.html) · [Evidence](../rsi/evidence/regime-confirmation.json) |
| Compare all projected meters under matched demand. | At 1,000 requests, the candidate made 350 fewer origin calls yet cost $1.20 more in the expected synthetic scenario. It cost $4.20 less when warm, $5.40 more when cold, and returned an unknown total delta when cache-write consumption was missing. | Accepted. Use `compare-workloads` to see the fixed fees, credits and metered lines alongside each scenario's total. [Evidence](../rsi/evidence/meter-coupling.json) |

The combined evaluation portions took about 25 ms on the development machine. The tariffs and counters were synthetic. The comparison says nothing about actual Ambleout costs or savings. In the fixture, the direct path costs $15 and the cached path costs $8.40 plus $0.012 per miss. They tie at 550 misses out of 1,000 requests, or 45% reuse. Actual break-even moves with tiers, credits, storage and other costs.

## Third round

| Hypothesis | Controlled comparison | Decision |
| --- | --- | --- |
| A reuse sweep needs to allow costs to turn around. | In the synthetic two-account tariff, projected cost delta was +$1.50 at zero reuse, −$0.50 at 40%, tied at 50%, and +$2.50 at full reuse. The sweep reported a sign-change bracket from 20–40% and the exact 50% tie. Stale tariffs yielded no rankings. | Accepted as an opt-in sweep. Sampled results do not establish all possible crossings. [Evidence](../rsi/evidence/reuse-sweep.json) |
| An explicit schedule can inform a separate conditional forecast. | The schedule removed 400 MB and 420 MB of error in two matching synthetic cases. When a scheduled event was cancelled, the conditional forecast added 400 MB of error. The ordinary outputs stayed identical for all three cases. | Accepted as a separate scenario. The source is supplied by the caller. [Evidence](../rsi/evidence/event-forecast.json) |

The fixtures use assumed tariffs and loads. They establish neither customer savings nor production forecast accuracy.

## Fourth round

Revision-aware reuse matched every response from the direct path in the isolated, access-controlled replay. Warm traffic needed 38 origin reads instead of 382. A remote revision check per authorised request would have raised that total to 420. Cold and high-churn traffic saved no origin reads. The TTL comparison returned 12 stale responses in the warm trace and 184 in the high-churn trace. The candidate cache stayed within 16 entries. The measurements support testing reuse where an authoritative revision is already available and cheap to read. Any real design still needs concurrency, authorization and version-source guarantees. [Evidence](../rsi/evidence/revision-reuse.json)

Frugal now ignores snapshots marked provisional. In the delayed-feed fixture, four provisional cumulative placeholders would previously have moved the forecast from 100 MB per day to zero. The explicit cutoff preserves 100 MB per day while the four snapshots are pending. The identical finalized series forecasts zero, and a series with no complete snapshot fails clearly. [Evidence](../rsi/evidence/measurement-latency.json)

After a two-day reporting gap, the allowance fixture went from 350 units confirmed remaining to 50 estimated remaining at the expected rate. The high scenario exceeded the allowance by 50 units. Thirteen local controls verified provisional and missing data, a real zero, calendar limits, precision and unchanged quote counts. The recorded suite took 4 ms. [Headroom evidence](../rsi/evidence/unreported-allowance-headroom.json)

The same timeline can now be priced. In the synthetic tariff, reported usage priced at $5, expected current usage at $7, and the high case at $15 against a $10 budget. Fifteen controls verified tiers, credits, stale or missing prices, and exact reuse for equal usage. The new output needed zero extra quotes when all bands matched an existing quote and four when every new usage scenario differed. The recorded local suite took 7 ms. [Priced headroom evidence](../rsi/evidence/priced-reporting-gap-headroom.json)

Across sixty withheld synthetic windows, there were 27 budget crossings. Reported usage caught none, the expected band caught 17, and the high band caught 19. The expected and high bands raised four and five false alerts respectively. An unannounced promotion cost $17 with both forecasts at $9. These rates estimate budget risk and leave enforcement to independent evidence. The local suite took 16 ms. [Transfer evidence](../rsi/evidence/reporting-gap-high-band-transfer.json)

A planned event can now be evaluated separately inside the reporting gap. In the synthetic promotion case one overlapping day changed the estimate from 600 to 750 units and from $7 to $19. Only a distinct billable usage required an additional quote. All eleven controls preserved the ordinary and full-cycle outputs, including overlapping-window rejection. The recorded suite took 10 ms. [Conditional evidence](../rsi/evidence/conditional-reporting-gap-headroom.json)

Forecasts with equal priced quantities now reuse one quote across three ordinary bands. An unchanged event used one quote instead of four. All eleven serialized reports matched, and nested meter and diagnostics edits stayed local to each case. The recorded 80-meter steady forecast went from 3.16 to 1.89 ms. The previous budget-crossing and headroom experiments fix their earlier absolute quote counts. Use their original candidate revisions to reproduce those counts. [Quote reuse evidence](../rsi/evidence/reuse-identical-forecast-quotes.json)

## Archived billing coverage

The reconciliation pass retained the archived **586,959 observed invocations** and left billed origin transfer and database egress unknown for that exact window. The other four cases used synthetic controls for compatible bills, a different window, duplicate reports and incompatible units. The result clarifies available evidence and cannot establish production savings. [Evidence](../rsi/evidence/usage-coverage.json)

## Bounded authority lookups

Under the fixture's batch snapshot contract, 240 warm requests needed 8 origin reads and 30 batched authority calls. An authority call could cost up to about 7.73 origin reads at break-even for that trace. Cold traffic needed all 240 origin reads plus 30 authority calls. When the authority was stale or missing, 160 requests fell back to direct reads, bringing that trace to 200 origin reads and 30 authority calls. Responses matched the direct baseline in all three traces. These are operation counts from a prototype, with no production latency, billing, or concurrent serving guarantee. [Evidence](../rsi/evidence/bounded-authority.json)

## Experiment selection under two budgets

The planner now maximizes the sum of estimated values for queues of up to 12 eligible experiments. In frozen controls, selection improved from 12 to 18 when time dominated, 6 to 16 when context dominated, and 8 to 19 when only one experiment could run. An unconstrained short queue and the larger greedy fallback kept their previous selections. The added median work was 3.6–8.3 microseconds per call on the local fixture. The values are synthetic inputs to scheduling, with no measured monetary return. [Evidence](../rsi/evidence/bounded-planning.json)

Experiments that individually exceed a session budget now count as deferrals before choosing the search method. Adding such experiments had moved the time and context controls to worse plans. The updated planner restored values of 18 and 16 and matched the exact oracle on all 60 seeded queues. The fully feasible 64-entry control kept its previous selection. The recorded local suite took 32 ms, including the independent oracle. [Feasibility evidence](../rsi/evidence/ignore-infeasible-scheduling-options.json)

Larger feasible queues now compare the existing time-density plan with rankings by absolute value and by the larger share of either resource. Thirty-one of forty held-out queues improved, from 3,553 to 4,203 in summed estimated value against an independent optimum of 4,286. The median of per-case planning times was 227 versus 327 microseconds in the recorded local runs. Short queues kept their plans. The earlier feasible-scheduler and precision fixtures deliberately recorded the old large-queue and equal-density choices. Reproduce those from the respective evidence revisions. [Ranking evidence](../rsi/evidence/bounded-multi-order-scheduling.json)

The exact planner now skips groups whose best possible value cannot improve its plan or whose lightest possible resource use would exceed a session budget. All 88 plans matched the original serialized output. Across 80 generated queues, exhaustive group checks fell from 62,794 to 3,851 combined group and branch visits. The median of per-case planning times fell from 267 to 104 microseconds in the recorded runs. The largest named limit used 154 branches in place of 4,082 groups. The full paired replay took 164 ms, including independent enumeration. [Exact search evidence](../rsi/evidence/bounded-exact-queue-search.json)

## Concurrent reads through a local database

The in-process prototype ran through a SQLite serving boundary with the same authorization and current-version query on every request. In five repeated runs, warm traffic went from 16 payload reads to one. When an update overlapped an earlier read, it went from 10 to two, and readers received the version authorized at entry. A tenant access check after revocation still returned denied. The cold case saved no reads, and retry after a simulated read failure succeeded. The longest tested cache and in-flight sets held eight entries each. These are local operation counts with no production latency or financial result. [Evidence](../rsi/evidence/concurrent-revision.json)

## Reusing the comparison baseline

When a comparison keeps its baseline assumptions fixed, Frugal evaluates that baseline once. The 20-point sweep used 22 quotes instead of 42 and returned the same report. All seven serialized results matched, including the stale price, unknown meter, allowance and credit, changing baseline, and mismatched demand controls. Median time for the largest sweep fell from 1.10 to 0.84 ms. Some small cases ran slightly slower, so the repeatable saving is in quote count. [Evidence](../rsi/evidence/sweep-effort.json)

## Evidence revision checks

The recorder now checks that the report names a full Git commit that follows its pinned protocol and, where specified, its frozen baseline. It preserved all fourteen prior decisions, including the two rejections, and rejected six variants the previous check accepted. The local suite took 454 ms versus 355 ms before the change. Commit ancestry identifies a valid revision for review. Authenticating outcomes still requires checking the evidence and rerunning the experiment. [Evidence](../rsi/evidence/evidence-provenance.json)

## Focused review coverage

Focused scans now flag common dependency, routing, and deployment changes for a wider review. The seven fixtures include a deleted hosting file, an unread workflow, a lockfile change, and a narrow code change. Existing findings and source-read counts stayed the same in every fixture. The hint comes from filenames and applies to a limited set of conventions. [Evidence](../rsi/evidence/focused-coverage.json)

## Regression checks at matched demand

An optional policy field now checks selected demand counters before applying regression thresholds. The old gate treated a run with half the requests as a resource improvement. The new gate marks it as an unmatched workload. It reports missing and wrong-unit counters as unknown. A real zero and an unavailable cost remain distinct, and absolute caps and policies without the option behave as before. [Evidence](../rsi/evidence/policy-demand-match.json)

The archived Ambleout human replay and both replays that ignored `robots.txt` passed the matched-request origin gate. The crawler that followed `robots.txt` made 1,500 requests before and 1,209 after. Frugal still reports the raw counts and withholds the like-for-like verdict. [Replay evidence](../rsi/evidence/ambleout-demand.json)

An opt-in measured partition check caught apparent savings when the total stayed at 100 requests and the heavier class fell from 30 requests to 10. It also blocked incomplete, overlapping, fractional or wrong-unit counts. All seventeen controls kept the absolute cap results and a comparable approved increase still passed. [Partition evidence](../rsi/evidence/measured-workload-partition-gate.json)

## Graph-free brief scans

Brief scans retain their ranked findings and coverage fields while skipping local import resolution, TypeScript alias parsing, and graph construction. All five brief and full output pairs matched their previous reports exactly. On the TypeScript fixture the brief scan made zero local import resolutions instead of 70, read 72 files instead of 73, and took a local median of 2.64 ms instead of 4.33 ms. The docs-only control saved no work and ran slightly slower in the recorded timing. [Evidence](../rsi/evidence/brief-graph-effort.json)

## Git inventory process count

Focused scans now ask Git for paths relative to the scan directory. Successful inventories use three Git processes instead of four. The controls preserved subtree boundaries, staged edits, deletions, ignored files, and names containing tabs or newlines. A repository path ending in a newline now works. Local elapsed times varied substantially, so Git process count is the comparison. [Evidence](../rsi/evidence/relative-git-inventory.json)

## Batched evidence input reads

The recorder reads its pinned protocol, runner, and available frozen baseline in one Git call. Rechecking 20 historical decisions used 76 Git calls instead of 112. Outcomes stayed the same, and all four invalid controls were still rejected. Summed local validation time fell from 519 to 388 ms. [Evidence](../rsi/evidence/batch-evidence-inputs.json)

## Immutable historical baselines

The two earliest scan baselines previously came from the checkout. An edited copy could invalidate a genuine report or admit a report with matching false counts. The verifier now uses the original committed baselines and retains the prior forecast rejection. An initial fix added a Git invocation for both reports and lost part of the batch savings. The final check reads the original protocol anchor from each pinned baseline report and preserves the 76-call result. [Evidence](../rsi/evidence/legacy-baseline.json)

## Supabase Realtime allowances

The supplemental package profiles matched all 100 independently calculated rates and the published billing examples. They keep charge-free included usage distinct from unknown overages on the Free plan. The modeled $10 message charge at 8.5 million messages and $20 connection charge at 1,700 summed peak connections exclude base and compute charges. [Tariff controls](../rsi/evidence/supabase-realtime-packages.json)

The follow-up counts each project's highest successful connection reading before summing the peaks. In a non-overlap fixture, two projects each reached 450 connections, with a maximum simultaneous count of 450. The billed basis was 900. Combined with 5.1 million messages, the modeled Realtime charge was $12.50. All 100 generated cases matched independent totals and prices. The simultaneous maximum was lower in 95 cases. Incomplete message or connection input left the upper bound open. The local pricing and aggregation controls took 3 ms and 16 ms respectively. [Aggregation evidence](../rsi/evidence/supabase-realtime-usage-rating.json) · [Supabase project peak rules](https://supabase.com/docs/guides/platform/manage-your-usage/realtime-peak-connections)

```sh
python3 benchmarks/rsi_supabase_realtime_tariff.py --anchor c7dc3ac --baseline a96bdc7
python3 benchmarks/rsi_supabase_realtime_rating.py --anchor cce505f --baseline ce18ebe
```

A mocked transport test used the pinned Realtime SDK with JSON protocol 1. Three send-only publishers switched to three HTTP calls and kept the same six viewer deliveries. Mock peak connections fell from five to two and billable message units from 15 to nine. A publisher that needed incoming messages kept its WebSocket and received the same events. An HTTP rate-limit control lost delivery and failed the quality comparison. Near an assumed allowance boundary, the modeled overage was $12.50 before and zero after. With both allowances available, both modeled overages were zero. The eight controls ran in 54 ms once the harness drained the mock disconnect timers. Hosted authorization, actual latency and total costs were outside the local test. [Transport evidence](../rsi/evidence/supabase-realtime-send-only-transport.json) · [Supabase broadcast transports](https://supabase.com/docs/guides/realtime/broadcast)

```sh
sdk_dir=$(mktemp -d)
cp benchmarks/supabase_realtime_local/package*.json "$sdk_dir/"
(cd -P "$sdk_dir" && npm ci --ignore-scripts --no-audit --no-fund)
FRUGAL_SUPABASE_NODE_ROOT="$sdk_dir" python3 benchmarks/rsi_supabase_send_only.py --anchor 9b865b7 --baseline b770b9d
```

A static follow-up kept potential Broadcast message charges separate from subscription connections. Eighteen local controls preserved source reads, generic Supabase discovery and projection findings. An HTTP-only route had no connection meter even when another route subscribed. Topic strings and fixture tokens stayed out of the report. The paired controls took 19 ms. [Transport trace evidence](../rsi/evidence/supabase-realtime-transport-discovery.json)

```sh
python3 benchmarks/rsi_supabase_realtime_discovery.py --anchor 65c80a6 --baseline 569256b
```

An independent pool replay then compared private publishers with the authorization pool held fixed. The all-REST option took ten checks and reached an 11-tick wait against a three-tick limit. Leaving the busiest publisher on a socket took three checks, kept the wait to two ticks and reduced the modeled overage from $10 to zero in that fixture. With strict cross-publisher ordering, the selected result kept all three sockets. Across 100 generated workloads the selector matched an independent discrete clock. It chose a mix in 25 cases and reduced modeled overages from a feasible all-socket baseline in 27. The suite took 105 ms. It assumes one verified private topic, fixed check times and valid authorization through the replay. [Authorization pool evidence](../rsi/evidence/realtime-private-authorization-pool.json)

```sh
python3 benchmarks/rsi_private_publisher_pool.py --anchor 187a3e2 --baseline 98c1554
```

## Aligned shared peaks

The overlay bound matched all 120 exhaustively enumerated cases. It reduced the upper bound in 39 relative to adding independent whole-window peaks. In the illustrative connection fixture, the aligned range of 480–500 cleared the included allowance at both ends. Independent peaks gave 900 and a modeled $10 overage. Partial or truncated observations still returned no upper number. The paired suite took 11 ms. [Bounds evidence](../rsi/evidence/bound-aligned-peak-overlays.json)

```sh
python3 benchmarks/rsi_aligned_peak_overlay.py --anchor e66e052 --baseline 9fd2ef3
```

## Phased work within peak capacity

The headroom scheduler projected every phase against the background profile. One fixture had only one valid start, which put its higher-demand phase into the quiet interval. A start-only check would have admitted another fixture even though the job spilled into a busy interval. The solver matched every tested start against a direct replay across 140 generated workloads, including 12 unresolved cases. A trillion-tick scenario returned three valid starts using two profile segments. The suite took 4 ms. The calculation assumes one job and reviewed load levels. [Scheduling evidence](../rsi/evidence/phase-aware-headroom-scheduling.json)

```sh
python3 benchmarks/rsi_phase_headroom.py --anchor 2424d51 --baseline ee6be5c
```

The variable-duration extension matched all 140 generated tests against exhaustive duration combinations. A case had three tentative start positions and no guaranteed start. Another could place each heavy phase in isolation, but could never place them consecutively. Its feasible set was empty. The trillion-tick control retained one guaranteed and three possible starts. The paired run took 12 ms. Independent timing ranges are the input assumption. [Variable-duration evidence](../rsi/evidence/variable-phase-headroom-scheduling.json)

```sh
python3 benchmarks/rsi_variable_phase_headroom.py --anchor b267fec --baseline 0f47f2c
```

For reviewed timing and load patterns that vary together, Frugal now tests one shared start across named scenarios. Two seven-tick runs shared a guaranteed start. Treating the two phase durations independently would allow a ten-tick run and erase that guarantee. A separate control had a valid start in each scenario and no start that worked in both. All 120 generated combinations matched exhaustive enumeration. The paired run took 23 ms. Coverage depends on the supplied scenarios. [Joint timing evidence](../rsi/evidence/joint-phase-headroom-scenarios.json)

```sh
python3 benchmarks/rsi_joint_phase_scenarios.py --anchor 699d298 --baseline f114cfd
```

The next pass shared preparation of the background profile within a multi-scenario run. A 16-scenario workload with 240 segments and three meters went from 11,520 range validations to 720. All seven reports and input errors matched. Separate profile overrides and a changed profile in a later run were validated independently. The paired controls took 7 ms. [Preparation evidence](../rsi/evidence/reuse-shared-headroom-profile.json)

```sh
python3 benchmarks/rsi_prepare_schedule_profile.py --anchor c78175e --baseline 26f55c4
```

The serial worker planner found a schedule for all jobs in an out-of-order control and rejected a collision between individually feasible jobs. All 100 generated schedules matched exhaustive replay. The solver also handled twelve jobs with start times near a trillion ticks. The paired run took 20 ms. The planner assumes fixed durations and one worker. [Serial scheduling evidence](../rsi/evidence/serial-worker-headroom-scheduling.json)

```sh
python3 benchmarks/rsi_serial_worker_headroom.py --anchor 57f8eed --baseline a24d8fc
```

## Shared observer polling

A local Query Core 5.108.4 experiment tested whether consolidation would reduce endpoint fetches. Across 30 matched cases, timer registrations fell from 694 to 255 and callbacks from 286 to 182. Both variants initiated 117 mocked query functions. Three rotating traces shifted fetch times enough to change sampled versions. The network savings hypothesis failed. The test used one application cache key at a time, a synthetic clock and mocked latency. It did not measure browser timer throttling, production traffic or infrastructure charges. [Rejected experiment](../rsi/evidence/tanstack-shared-polling-wire-savings.json) · [TanStack polling semantics](https://tanstack.com/query/latest/docs/framework/react/guides/polling)

```sh
trial_dir=$(mktemp -d)
cp benchmarks/tanstack_local/package*.json "$trial_dir/"
(cd -P "$trial_dir" && npm ci --ignore-scripts --no-audit --no-fund)
FRUGAL_TANSTACK_NODE_ROOT="$trial_dir" python3 benchmarks/rsi_tanstack_shared_polling.py --anchor 8676672 --baseline d7977b9
```

A clean install exposed that the first npm lock had recorded a temporary installation path. Frugal regenerated the lock from a physical project directory and reran both experiments from a fresh `npm ci` install. The pinned package version and integrity stayed the same, and all 30 and 32 compared result rows reproduced. [Portable lock](../benchmarks/tanstack_local/package-lock.json)

The follow-up scanner detected five source sites with explicitly enabled background polling. All 25 fixtures preserved source reads and unrelated findings in full and brief scans. Default or disabled polling, ambiguous options, apparent shadowing and private literals stayed out of the findings. The paired run took 41 ms. Source declarations identify candidates for measurement. [Detection evidence](../rsi/evidence/tanstack-background-polling-signal.json)

```sh
python3 benchmarks/rsi_tanstack_background_detection.py --anchor dc3a33f --baseline f2ca830
```

Under one controlled visibility profile, pausing background polling preserved all declared freshness targets while reducing eight query calls to three. Returning to the page added two mock milliseconds of waiting. The stricter first-frame case missed one requirement and the required background case missed three. Across all 32 traces, six complete cases met the same requirements and saved 21 calls. Nineteen traces lost at least one successful freshness check. No application defaults were changed. [Visibility replay](../rsi/evidence/tanstack-visibility-freshness-tradeoffs.json)

With the locked TanStack runtime installed as above, use:

```sh
FRUGAL_TANSTACK_NODE_ROOT="$trial_dir" python3 benchmarks/rsi_tanstack_visibility.py --anchor 8676672 --baseline d7977b9
```

## Unchanged cycle state

On both local SQLite and local PostgreSQL, six of 14 cases per store skipped a redundant cycle write. Zero-unit admissions retained their durable keys and in-flight limits. Exact settlements retained their receipts and released capacity. A batch with an offsetting refund and overrun retained the write that freezes the cycle. Forced receipt and cycle-update failures still rolled back the whole transaction. The 28 paired controls took 2.08 s including disposable database setup. [Write evidence](../rsi/evidence/skip-unchanged-cycle-writes.json)

A follow-up omitted the cycle read in five of 12 cases per store. Two workers simultaneously settling the same receipt used one receipt update and zero cycle reads. A changed settlement following an exact one still used one cycle read and preserved the correct total. The 24 controls took 1.14 s locally. The experiments count database statements. Storage write amplification, production latency and invoice impact remain unmeasured. [Read evidence](../rsi/evidence/skip-exact-settlement-cycle-reads.json)

```sh
python3 benchmarks/rsi_unchanged_cycle_writes.py --anchor 4ee6e16 --baseline 5eb4132
python3 benchmarks/rsi_exact_settlement_reads.py --anchor fae7e38 --baseline 3161cc5
```

## Usage and tariff changes

Repricing both usage samples under both tariff sets matched all 96 independent fixtures. Holding only the older tariff produced a different usage contribution in 91 of those deliberately varied cases. In the direction control, older prices implied a $10 drop from the new usage mix. The second tariff implied a $50 increase. Their symmetric usage contribution was $20, and the tariff contribution was another $20. In the separate invoice example, the observed input delta exceeded the modeled delta by $6, which remained unexplained. Cases with an undefined crossed charge withheld the split and retained the supplied invoice delta.

The paired suite took 31 ms locally. The examples use synthetic billing records and prices. Price-volume decomposition has established uses in official statistics. Frugal uses a two-order average over nonlinear tariffs. [Evidence](../rsi/evidence/bill-change-attribution.json) · [Price index theory](https://www.abs.gov.au/statistics/detailed-methodology-information/concepts-sources-methods/2018/price-index-theory#resolving-expenditure-aggregates)

```sh
python3 benchmarks/rsi_bill_change.py --anchor bcbf33d --baseline f8a982f
```

## Historical workload mix replay

Pricing rates jointly keeps trade-offs between meters visible. The substitution fixture gave $160 for each historical mix. If both peaks occurred together for the first time, the estimate was $260, the same as the ordinary high scenario. The ordinary forecast still found a possible crossing of the $200 cap. In the simultaneous-surge fixture, the replay maximum retained the full $280 modeled peak.

All 80 generated cases matched independent arithmetic for allowances, rounded blocks and separate or shared credits. The replay added no quotes to the seven-interval repeated-usage fixture. The 16 named controls and generated suite took 95 ms locally. This is deterministic scenario analysis. Historical mixes provide neither a coverage probability nor evidence about future traffic. Preserving vectors has been used in multivariate scenario research, including methods with fitted residuals and much longer observations. [Paired evidence](../rsi/evidence/aligned-usage-replay.json) · [Multivariate scenario research](https://www.ecb.europa.eu/pub/pdf/scpwps/ecb.wp3314~d53b357635.en.pdf#page=10)

```sh
python3 benchmarks/rsi_aligned_usage_replay.py --anchor 7fdfa3e --baseline 27a0347
```

## Shared budget crossing searches

Forecast bands with identical usage rates for every priced meter now share their search for the first day that reaches the budget. Three fixtures used eight price calculations instead of 18. All eight serialized forecasts matched, including the three distinct crossing days and cases where a budget decision was unknown. [Evidence](../rsi/evidence/shared-budget-crossing.json)

## Rejected read-first admission

A SQLite prototype checked for a duplicate before opening the normal write transaction. In the retry-heavy case it cut write-lock acquisitions from 100 to 10. The fresh workload still needed 100 writes and added 100 probes, exceeding the frozen overhead limit. All decisions, receipt checks, and budget totals matched, including eight admissions under contention. The prototype remains in the benchmark, with no change to the runtime governor. [Evidence](../rsi/evidence/sqlite-replay-fast-path.json)

## Bounded admission replay hints

A 32-entry hint moved 81 of 100 retry-heavy admissions from write transactions to authoritative reads. Fresh requests still used exactly 100 write transactions and zero probes. Restart, stale hint, operation mismatch, and the contended budget cap all preserved their decisions. The pinned run's serial replay took 51.0 ms versus 15.1 ms despite fewer write locks. The hint remains a local prototype while its latency cost is unresolved. [Evidence](../rsi/evidence/bounded-sqlite-hints.json)

Eighty identical external budget observations used one SQLite ledger row update. Thirty repeated observations concurrent with admissions used zero updates and preserved all 18 admissions, twelve deferrals and final usage. Transactions, decreasing-observation rejection, restart and frozen behavior matched the baseline. The recorded suite took 123 ms versus 85 ms before the change, and another candidate run took 70 ms. The repeatable change is in executed SQL updates. [Checkpoint evidence](../rsi/evidence/repeat-external-budget-checkpoint.json)

The read-only checkpoint prototype replaced 79 write-lock acquisitions with authoritative reads in the repeated fixture and 30 under concurrent admissions. Fresh reports took no extra probes. In seven alternating trials, median serial repeat time was 13.0 versus 13.8 ms, mixed time was 18.8 versus 13.9 ms, and the same admissions fit the cap. A stale hint or simulated read error fell back to the locked path. The prototype remains in the benchmark while the operational benefit is unmeasured. [Prototype evidence](../rsi/evidence/external-checkpoint-read-hint.json)

## Python iteration analysis

The scanner now considers repeated calls in Python comprehensions and generators. It skips one-time iterable setup and loop completion blocks unless an outer loop repeats them. Across ten snippets with counted calls, the old scan found three of eight repeated locations and added two false positives. The updated scan found all eight with no false positives in this fixture. These are method-name signals. Confirm that calls reach a metered service in the application. [Evidence](../rsi/evidence/python-iteration-fanout.json)

On a local asyncio workload, a fixed worker pool and a semaphore inside a full gather both completed 12,000 operations with 16 active slots. Live work tasks fell from 12,000 to 16, median peak traced Python allocations fell from 17.1 MB to 0.73 MB, and elapsed time fell from 78.0 to 21.1 ms across three measurements. An eight-job fixture had the same live task count under either approach. Ordered results, per-item failure handling and cancellation cleanup matched the tested contract. The code measures Python allocations and synthetic operations. Actual application memory and billable calls need their own evidence. [Async task evidence](../rsi/evidence/bounded-async-task-footprint.json) · [Python task behavior](https://docs.python.org/3/library/asyncio-task.html#running-tasks-concurrently)

The scanner now flags supported direct `asyncio.gather` expansions over runtime collections. It found five in 22 controls and preserved existing findings. The rule recognizes direct module imports, named aliases and one synchronous comprehension. Shadowed imports, explicit small call lists, opaque task lists and nested or async comprehensions remained outside the signal. The 8 ms suite also checked short reports and lesson selection. Use the finding to inspect the actual workload size and failure contract. [Static signal evidence](../rsi/evidence/asyncio-eager-comprehension-signal.json)

An uncaught failure ruled out an automatic worker-pool replacement. In both failure scenarios, default gather raised the original exception and seven sibling jobs completed. The TaskGroup raised an exception group and stopped the remaining work. It preserved the one effect that had already completed in the later-failure scenario. Success and explicit cancellation still matched, and no tasks leaked. The same results reproduced on Python 3.11 and 3.13. [Failure contract evidence](../rsi/evidence/async-worker-failure-contract-transfer.json)

## Retrieving failed experiments

Filtering lessons by outcome surfaced both failed forecasts and the rejected SQLite probe within the existing result caps. A deployment query with no failure returned an empty list, and the default output stayed byte-for-byte identical. [Evidence](../rsi/evidence/memory-outcomes.json)

## Stale meter observations

When a meter went missing at the latest complete snapshot, Frugal retained its last valid reading and age for investigation. A real historical zero stayed visible. Provisional values, changing units, and decreasing cumulative counters did not become usable readings. All seven cases kept their previous forecast and budget results. [Evidence](../rsi/evidence/stale-meter-observation.json)

## Auditing saved decisions

`python3 scripts/rsi.py audit` checks decision metadata and artifact checksums without running Git or benchmarks. It passed 29 saved decisions and identified five kinds of invalid records in the controlled test. Reads reject named pipes, which previously could block the process. Checksums detect changes against the saved log. The pinned harness remains the independent reproduction step. [Evidence](../rsi/evidence/evidence-log-audit.json)

## Concurrent recording

Two simultaneous record commands could both report success while one decision went missing. The first fix held a local lock across validation and replacement. Trials preserved distinct decisions, allowed one success for duplicate submissions, and allowed the second writer to finish when the first failed. [Evidence](../rsi/evidence/concurrent-recording.json)

The follow-up moved independent validation outside the lock. Before writing, the recorder rereads the latest checkpoint and verifies that the selected entry, effective protocol anchor, and evidence bytes still match. An unrelated writer finished before the paused verifier in all eight controls. Duplicate submissions still stored exactly one decision. A changed artifact had previously produced a checksum mismatch after recording, and the new check refused to write it. The controlled suite dropped from 3.15 s to 18 ms because it removed waits on an artificial barrier. Single-writer performance was outside this comparison. The temporary fixture resolved platform-specific path aliases before the frozen baseline was captured. [Checkpoint evidence](../rsi/evidence/short-recording-critical-section.json)

## Composing finalized usage windows

An opt-in additive mode resolved three finalized fragments to 10.25 units, including a real zero. Gaps, overlaps, duplicate reports, and provisional or unconfirmed fragments yielded no resolved total. Scope and unit checks still apply, and exact matching remains the default. The test covers controlled data; the archived Ambleout billing fields remain unknown. [Evidence](../rsi/evidence/additive-windows.json)

## CLI cold starts

Eight isolated CLI commands now load one to four project modules each instead of 12. Their stdout, stderr, exit codes, and generated guard bytes matched exactly. Local wall time was shorter in these runs, though it varied between invocations. Module count is the reproducible result. [Evidence](../rsi/evidence/lean-cli-startup.json)

## Resource-only commands skip the pricebook

Measured policies and meter-only forecasts now use their supplied counters without loading the catalog unless an override is requested. A measured gate ran successfully with the catalog unavailable. Healthy outputs and exit codes matched, including the measured cost, projected policy, and explicit override controls. [Evidence](../rsi/evidence/unpriced-paths.json)

## Tracing a route to possible meters

`trace` follows statically resolved imports from a route and reports one evidence chain per possible service plus reachable findings. In the mixed fixture it linked a catalog route to Postgres and Supabase while excluding the upload route's object storage. Depth and file limits worked in a cyclic graph. Runtime execution and bill attribution require separate evidence. [Evidence](../rsi/evidence/route-meter-trace.json)

Four Python fixtures extended the trace to explicit relative imports. The worker reached Postgres and Supabase, while a package import reached an AI SDK. A local module sharing a provider name and an import outside the scan root produced no provider links. The scan read the same files as before. [Evidence](../rsi/evidence/python-relative-imports.json)

The Ambleout source check then compared 534 historical files and 551 updated files from two local archives. Dynamic-rendering signals went from three canonical routes to zero and remained present on all three filtered routes. Every trace could still reach Postgres. The static graphs identify where to measure. The archived traffic replay estimates request-time work separately. [Archived route evidence](../rsi/evidence/ambleout-route-graph.json)

## Pacing hints for optional jobs

The opt-in retry hint reduced 51 byte-limited admission attempts and 41 spending-limited attempts to two each. The first eligible times and ledger results stayed the same. Essential, frozen, in-flight, and rollover controls received no hint. Competing work kept a job deferred at its original hint time, so the caller must recheck admission and preserve its deadline. [Evidence](../rsi/evidence/paced-retry.json)

Within one admission transaction, decisions can reuse the optional ceiling for the same observed second. A batch with 16 admissions kept all 16 clock readings and reduced ceiling calculations from 64 to one. A batch that crossed the end of the billing cycle rejected the same late request. All seven SQLite controls matched actions, retry dates and ledger state. The paired run took 10 ms. [Pacing reuse evidence](../rsi/evidence/reuse-governor-pacing-limits.json)

Retry hints also reuse calculations while ledger totals stay unchanged. A batch of 16 deferred jobs used three calculations instead of 48. A positive reservation changed the next retry hint from second 77 to second 82, and a zero-cost reservation left it at 77. All nine controls matched clock reads, decisions and ledger state. The paired run took 18 ms. [Retry hint reuse evidence](../rsi/evidence/reuse-unchanged-ledger-retry-hints.json)

## Offline Cloudflare Workers estimates

The adapter imports a reviewed, ungrouped summary as diagnostic estimates. Nine local fixtures covered decimal counts, real zero, empty data, and GraphQL and scope errors. Billed counts and CPU stayed unknown, and the output excluded the raw provider metadata. No authenticated requests were made. [Evidence](../rsi/evidence/cloudflare-offline-import.json) · [Cloudflare Analytics sampling](https://developers.cloudflare.com/analytics/graphql-api/sampling/)

The Durable Objects importer keeps request estimates, reported CPU and peak storage separate from rated requests, billed duration and monthly storage. Twelve controls checked zero and missing values, scope, malformed groups, redaction, the CLI and compatibility with the Workers adapter. The paired run took 73 ms. [Durable Object Analytics evidence](../rsi/evidence/durable-object-analytics-estimates.json)

## Reproduce Durable Object compute pricing

Wrangler discovery surfaced potential compute meters and selected Durable Object guidance on the five fixtures with binding evidence. The remaining seven controls returned none. Every case kept the same config reads and calls to the parser entrypoint. Its content filter now admits Durable Object configs for decoding. Reports omitted identifying names and capped scope details at 64. The paired run took 15 ms. [Binding evidence](../rsi/evidence/wrangler-durable-object-binding-evidence.json) · [Provider workflow](../references/providers-cloudflare.md#find-durable-object-bindings)

Declarative exports supply a separate storage and lifecycle signal. Ten controls preserved the binding evidence and compute meter counts, kept environment names private and classified invalid or mixed migration declarations. The paired run took 13 ms. These counts describe source declarations. [Export evidence](../rsi/evidence/wrangler-durable-object-export-evidence.json)

The dated compute profile reproduced the provider's four examples at $5.15, $142.95, $419.30 and $20.65 including one Workers subscription each. Eleven controls preserved existing tariffs, showed the first chargeable blocks, and kept an unavailable duration unknown. The local calculation took 1 ms. The examples illustrate distinct workloads and their supplied durations. [Tariff evidence](../rsi/evidence/durable-object-compute-tariff.json) · [Provider examples](https://developers.cloudflare.com/durable-objects/platform/pricing/#compute-billing-examples)

A request worksheet reproduced the request counts in all four published workloads. At the allowance boundary, the eligibility of one inbound message left a synthetic request-only charge between $0 and $0.15. All 17 controls passed in 38 ms, including the CLI. This models the documented ratio and price blocks from supplied counts. [Request rating evidence](../rsi/evidence/durable-object-rated-requests.json)

A local replay now counts overlapping billable intervals once per Durable Object. It matched 120 generated occupancy cases. Removing an idle socket hold reduced a fixture from 100 ms to 4 ms. A separate blocker erased the benefit in another case, and extra wake work changed a third from 5 ms to 25 ms. Missing intervals kept the result bounded. The paired run took 46 ms including the CLI. These are projections over supplied traces. [Duration evidence](../rsi/evidence/durable-object-duration-replay.json) · [Provider workflow](../references/providers-cloudflare.md#replay-billable-duration)

Paired bounds handle unknown intervals shared by both designs. Across 80 exhaustive small cases, they agreed with the oracle and narrowed 35 ranges. In one fixture, a 6 ms socket hold could save anywhere from 0 to 6 ms because the shared work might already occupy that time. The paired run took 170 ms. [Paired duration evidence](../rsi/evidence/durable-object-paired-duration-bounds.json)

```sh
python3 benchmarks/rsi_durable_paired_duration.py --anchor b8aae5d --baseline c98f483
```

## Reproduce Durable Object alarm scheduling

A local SQLite-backed object kept the expected schedule after each request, after clearing an alarm, and after a forced eviction. Comparing the stored timestamp before setting it reduced 64 identical writes to one and added 64 reads. The 16 concurrent duplicate intents also performed one write. All 24 distinct times required a write and an additional read each. The paired run took 1.588 seconds. These are counts of methods invoked by the test. [Alarm evidence](../rsi/evidence/durable-object-alarm-write-dedup.json)

Use the lockfile and temporary directory from the [D1 benchmark setup](#review-reads-and-writes-on-d1).

```sh
FRUGAL_D1_NODE_ROOT="$d1_lab" python3 benchmarks/rsi_durable_alarm.py --anchor f39b43c --baseline c1dc78a
```

A single-owner prototype reduced those 64 additional reads to one. It kept every write count and scheduled time, reread storage after forced eviction, and delivered the same two alarms when a completed timestamp was explicitly scheduled again. The paired run took 648 ms and three repeats matched its counters and outcomes. The fixture controls all writes and invalidates the local timestamp on alarm delivery. [Reuse evidence](../rsi/evidence/durable-object-alarm-memo.json)

```sh
FRUGAL_D1_NODE_ROOT="$d1_lab" python3 benchmarks/rsi_durable_alarm_memo.py --anchor a709080 --baseline 87e2101
```

## Measure Durable Object page queries

In the local SQLite runtime, five results and one extra row preserved the ordered page and whether more results were ready. The bounded query materialized six records instead of 10,000 on the dense filter. Both unindexed versions still read 20,011 rows. An index that matched the filter and sort reduced this to six reads, increased the database footprint from 159,744 to 344,064 bytes, and doubled row writes on the tested insert. A primary-key-ordered page also reached six reads using its existing order. The five controls passed in 426 ms. These counters describe the local queries and exclude an account invoice and compute charges. [Page query evidence](../rsi/evidence/durable-object-bounded-cursor.json)

```sh
FRUGAL_D1_NODE_ROOT="$d1_lab" python3 benchmarks/rsi_durable_cursor.py --anchor dd08ac5 --baseline 686d213
```

A follow-up kept early observations as lower bounds. A 10-read policy passed on six final reads, stayed undecided on one early read, and rejected the complete 10,011-read query. It also rejected an unfinished query once the observed lower bound already exceeded 10. The 15 controls took 71 ms including the import CLI. [Cursor policy evidence](../rsi/evidence/durable-object-cursor-evidence.json)

## Model Durable Object placement and latency

A local model grouped four requests that mostly waited for external work. Active time fell from 408 to 105 ms, and the slowest request gained 3 ms. A 2 ms latency allowance ruled out that placement. CPU-only work gained zero active time, and a mixed case that would save 45 ms added up to 25 ms of latency and was rejected. All 120 seeded cases matched the independent time-step simulator. It selected grouping in 15. The run took 9 ms. These are modeled times under one CPU lane per object and interleavable non-storage waits. [Placement evidence](../rsi/evidence/durable-object-io-placement.json)

```sh
python3 benchmarks/rsi_durable_placement.py --anchor 4246321 --baseline 14cb6c3
```

Checking only fully shared and fully separate CPU layouts missed a case where an intermediate layout added 9 ms against an 8 ms allowance. Enumerating the five possible layouts rejected grouping. All 600 seeded cases matched the reference, with wider ranges in 50. Three cases could give a misleading approval at the boundary suggested by the two extremes. None did at the generated limits. The run took 254 ms. The experiment models possible layouts under the same arrival and CPU assumptions. [Isolate layout evidence](../rsi/evidence/durable-object-isolate-layout-bounds.json)

```sh
python3 benchmarks/rsi_durable_isolate_layout.py --anchor 7fae5aa --baseline 09dffde
```

If every merge is admissible and all candidate objects could share one CPU lane, partial groups cannot improve the worst-case latency or guaranteed active-time reduction of the full group. The reduced search matched the exhaustive objective in all 140 seeded workloads and cut the number of replays from 8,400 to 2,240. With independent lanes established for the candidate and baseline, a partial grouping saved 202 modeled ms and added at most 1 ms per request where the full grouping exceeded the 2 ms limit. The run took 181 ms. This applies to the stated scheduling model. [Search evidence](../rsi/evidence/durable-object-placement-search.json)

```sh
python3 benchmarks/rsi_durable_placement_search.py --anchor 8db805d --baseline 26351cc
```

The local runtime also let us remove the object hop altogether for a response that depends on no object state. During a held refresh, all 12 independent requests finished before release and object calls fell from 14 to two. The state-dependent request still waited, saw the committed version, and matched the original response. Authorization, not-found responses, and cache headers matched. The paired run took 433 ms and all three repeats agreed. [Routing evidence](../rsi/evidence/durable-object-independent-routing.json)

```sh
FRUGAL_D1_NODE_ROOT="$d1_lab" python3 benchmarks/rsi_durable_independent_routing.py --anchor 5f1b14d --baseline c7eee8a
```

The scanner now flags directly awaited fetches at the start of supported request gate callbacks. It found six sites across five fixtures, including the local routing benchmark. Fourteen negative fixtures stayed clear, source reads stayed the same and unrelated findings matched. The paired run took 9 ms. The signal points to a serialization boundary for review. [Gate discovery evidence](../rsi/evidence/durable-object-external-gate-signal.json)

The original first-choice lesson for that signal covered alarm scheduling. Scoped retrieval now returns the tested routing lesson first and reduced the serialized result from 1,169 to 558 bytes. The first draft used 593 bytes and exceeded the frozen half-size threshold. All seven fixture pairs preserved their scan output and read counts. Alarm guidance is still available through the explicit `durable-object-alarms` topic. The paired run took 8 ms. [Guidance evidence](../rsi/evidence/scoped-durable-gate-guidance.json)

## Compare Durable Object RPC read shapes

Both a plain batch and a scoped handle reduced three top-level RPC calls to one. The handle still made three calls within that session. The local requests preserved results, ordering, authorization and application errors. At two modeled usage positions the reduced session count kept the same charge. At the third the request-only estimate fell from $0.30 to $0.15. The paired run took 352 ms. Transport retries and provider billing were outside this local replay. [RPC evidence](../rsi/evidence/durable-object-rpc-session-shapes.json) · [Published request accounting](https://developers.cloudflare.com/durable-objects/platform/pricing/#compute-billing)

```sh
FRUGAL_D1_NODE_ROOT="$d1_lab" python3 benchmarks/rsi_durable_rpc_sessions.py --anchor bd518e1 --baseline d52c2e2
```

## Supabase cached and uncached egress

The offline adapter split a synthetic 1,100 GB inclusive total into 300 GB uncached and 800 GB cached. It withheld the result when dates or scopes differed, a needed value was missing, or cached traffic exceeded the reported total. Billing evidence remained unknown in the fixture. No Ambleout egress values were inferred from those controls. [Evidence](../rsi/evidence/supabase-egress-split.json) · [Supabase dashboard meter definitions](https://supabase.com/docs/guides/platform/manage-your-usage/egress)

## Reapplying the frozen acceptance checks

`audit --verify` rechecks saved outcomes against their Git-pinned criteria. It preserved all 39 historical decisions and caught edited evidence even when the saved checksum was updated. The quick checksum audit still ran with no Git calls. Deep verification ran 152 Git calls over that history and does not execute the original workloads. [Evidence](../rsi/evidence/deep-log-audit.json)

## Compact progress reporting

`summary` returned the same decision totals and recorded durations in 196 bytes instead of reading a 38,475-byte state file into context. It keeps unknown time separate from a recorded zero. The duration covers the stored benchmark runs and excludes broader engineering time, agent tokens, and any actual spend. [Evidence](../rsi/evidence/progress-summary.json)

## Shared billing allowances

In a controlled example the app used 80 GB before and 40 GB after, both within the account's 250 GB allowance on their own. Including 230 GB of other unchanged workloads moved both variants past the allowance and exposed a $3.60 projected reduction under the fixture tariff. The app demand stayed at 100 requests even when its account traffic was 300. Unknown contributions kept totals unknown. [Evidence](../rsi/evidence/shared-allowance.json)

## Entry-point impact from a diff

The reverse trace linked changed TypeScript helpers and Python modules to the relevant routes and workers. Its seven fixtures preserved the original source-read counts and surfaced a deleted helper as unmapped. The first fixture version put a Python library under `workers/`, where the existing heuristic treats it as an entrypoint. The revised fixture places it in `lib/` and was frozen before candidate implementation. [Evidence](../rsi/evidence/diff-entrypoint-impact.json)

## Read TypeScript project configs once

The full scanner reuses file size and readability after parsing a TypeScript config. Across 15 scans all output fingerprints matched, including import links in nested projects and at the byte cutoff. A 24-project fixture needed 24 source reads instead of 48 and avoided rereading 197,880 bytes of decoded source. The paired suite took 27 ms. [Config read evidence](../rsi/evidence/single-read-project-aliases.json)

```sh
python3 benchmarks/rsi_tsconfig_reads.py --anchor 4ef4151 --baseline b588d5b
```

The detailed import graph also reuses up to 512 resolutions within a scan. A repeated-import fixture needed three lookups instead of 48 with the same 32 edges. All 12 reports matched, including separate project aliases, a changed config on the next scan, Python imports and a workload that exceeded the cache size. With unique imports the number of lookups stayed the same. The paired suite took 31 ms. [Import resolution evidence](../rsi/evidence/bounded-import-resolution-reuse.json)

```sh
python3 benchmarks/rsi_import_resolution_reuse.py --anchor 2d40d1d --baseline 1061d2b
```

A bounded prefix screen then skipped bare imports that could not match any configured alias. The cache churn fixture fell from 514 resolution calls to one. All 16 scans kept the same graph and file reads. A leading wildcard or a large prefix set still goes through normal resolution. Use the earlier experiment's recorded revision to reproduce its original resolver counts. [Prefix screen evidence](../rsi/evidence/bounded-alias-prefix-screen.json)

```sh
python3 benchmarks/rsi_alias_prefix_screen.py --anchor 0db980a --baseline 91fed59
python3 benchmarks/profile_import_scan.py
```

The matched profiling run compared three revisions over 12 repeats per 240-file fixture. At first, caching increased median CPU in the unique-import fixture from 30.4 to 32.1 ms. Screening reduced it to 21.7 ms. The mixed fixture went from 57.8 to 29.5 ms across both changes. On that unique fixture, peak traced Python allocation was 632,325 bytes originally, 1,009,539 with caching, and 640,328 with screening. The leading-wildcard fixture bypassed screening and gained most of its speed from caching. All reports matched. These are local samples from one machine. [Timing and allocation samples](../rsi/evidence/import-scan-overhead-profile.json)

The scanner also traces configured TypeScript aliases beginning with `#`. Four fixtures recovered both the route's provider dependency and the effect of editing its helper. Five controls preserved relative imports, ignored masked or malformed specifiers, and kept the nearest project scope. Source reads stayed the same. TypeScript path mappings describe resolution in source and do not establish runtime behavior. [Alias evidence](../rsi/evidence/hash-prefixed-typescript-aliases.json) · [TypeScript paths](https://www.typescriptlang.org/tsconfig/paths.html)

For Node package maps the scanner uses the nearest reviewed manifest, including when it appears later in the scan. Exact relative paths matched Node in the fixtures. The wildcard trial added five links and removed an invalid trailing-slash link. A more specific blocked or conditional mapping prevents a fallback to a broader wildcard. Both trials preserved source read counts. Run the exact trial from its recorded candidate revision to reproduce the earlier exact-only result. [Exact map evidence](../rsi/evidence/node-exact-local-package-imports.json) · [Wildcard evidence](../rsi/evidence/node-local-package-import-patterns.json) · [Node package imports](https://nodejs.org/api/packages.html#subpath-imports)

```sh
python3 benchmarks/rsi_node_import_patterns.py --anchor 1eed378 --baseline 05106c4
```


The provider alias trial recovered three source-line signals for recognized AI, Redis and Vercel dependencies. A declaration elsewhere in the repository, a privately named package or a malformed target did not create a route-level link. All nine paired fixtures preserved source reads. [Provider alias evidence](../rsi/evidence/node-provider-package-aliases.json)

The conditional trial recovered five links where a flat map selects an invariant target. Its 11 fixtures matched the expected dependencies and retained the same read counts. Node ran each fixture with its ordinary conditions and with an extra condition enabled. Diverging maps, maps without a default, blocked branches and nested conditions remain unresolved. The paired run took 890 ms including the Node processes. Reproduce earlier Node trials from the product revision recorded in each report. [Condition evidence](../rsi/evidence/node-invariant-import-conditions.json)

## Bounded active history

`archive decision <id>` or `archive lesson <id>` removes explicitly selected entries from active state once Git holds the same records. Decision artifacts must also exist at that commit with the stored checksum. Queued work stays active. The receipt gives the commit and path for recovering the selected entries with `git show`. [Evidence](../rsi/evidence/bounded-archive.json)

Use `python3 scripts/rsi.py lookup decision <id>` or `lookup lesson <id>` when an exact ID is known and the archive receipt is unavailable. Active entries take precedence and need zero Git processes. Local first-parent lookup reduced five or six Git processes to three in five controls, including an older record and a rejected one. The nine controls took 857 ms with temporary repository setup. The search defaults to 64 file revisions, stops at four MiB of snapshot data, and reports when a result was unavailable within those limits. [Lookup evidence](../rsi/evidence/bounded-historical-rsi-lookup.json)

Archived lesson search now accepts explicit topics. Seven controls used three Git processes and returned the newest historical snapshot for each result. A validated-only search kept a more recent rejection excluded. Result limits, byte caps and malformed-snapshot handling passed, and the paired run took 1.91 seconds including temporary Git fixture creation. [Topic search evidence](../rsi/evidence/bounded-archived-lesson-search.json)

Frugal's earlier history included a valid 65-lesson snapshot. Keeping the current active-memory cap out of historical parsing let a local R2 search inspect its full 64-revision budget instead of stopping at the 48th snapshot. The four compatibility controls took 457 ms. [Legacy archive evidence](../rsi/evidence/support-larger-legacy-lesson-snapshots.json)

The checkpoint follow-up closed temporary handles before replacement, preserved the old file when replacement failed, and rejected archives outside the checkout before creating a lock. It also rejected a committed malformed report even when its bytes matched the stored checksum. File-sharing failure was simulated locally. [Evidence](../rsi/evidence/checkpoint-lifecycle.json) · [Python temporary file behavior](https://docs.python.org/3.11/library/tempfile.html)

Six completed decisions and two overlapping lessons moved out of the active files after all 52 decisions passed verification. Use `git show f4b85f0:rsi/state.json` and `git show f4b85f0:rsi/knowledge.json` to recover them locally. The retained state still passed all 46 decision checks.

## Comparing architecture ranges

The interval frontier retained overlapping and touching options and ranked an option only when its supplied bounds demonstrated dominance. A budget range crossing the limit remained uncertain. Numeric examples kept their original results. The method compares worst and best bounds directly and assumes no probability distribution. [Evidence](../rsi/evidence/interval-frontier.json) · [Robust multiobjective approaches](https://arxiv.org/abs/1308.4616)

Pairing the same scenarios resolved one deliberate overlap. Option A used less money and responded faster in each matched case, while each option's combined range overlapped the other's. The paired solver still rejected a peak latency violation and withheld rankings for unavailable or unequal demand. [Evidence](../rsi/evidence/paired-scenario-frontier.json)

## Held-out weekday forecasts

The opt-in estimate reduced ordinary error from 180 MB to zero on the stable weekly and partial-week controls. Flat data, a single spike, a recent gap, and a pattern that had already disappeared produced no extra projection. When the weekly pattern ended only after the cutoff, the estimate added 180 MB of error. All eight ordinary outputs stayed byte-for-byte unchanged. [Evidence](../rsi/evidence/weekday-validation.json)

## Rejected duration weighting for uneven reports

Giving longer reporting intervals more weight removed 600 MB of five-day error after an oversampled burst and 250 MB after an undersampled rise. It increased errors in four other workloads. One old 15-day burst added 600 MB of error after six days of ordinary demand. The recent rise and fall each gained 375 MB of error. The forecast keeps the existing interval median. A cumulative reading after a gap gives the average over the gap and leaves the timing of any change unknown. [Synthetic holdout evidence](../rsi/evidence/irregular-forecast-duration.json)

## Scan-guided lesson selection

`retrieve --from-scan` uses saved provider and rule codes to select bounded lessons. Seven cases surfaced provider-specific findings or past failures without reopening source files. Unknown signals produced no suggestions. Manual tags and outcome filters still apply. [Evidence](../rsi/evidence/guided-memory.json)

Guided retrieval now checks specialized lesson prerequisites against saved product signals or explicitly requested topics. A generic Cloudflare fixture returned 208 JSON bytes instead of 1,001, and the generic Supabase fixture returned 234 instead of 1,002. The new results contained applicable lessons. A mixed trace returned three relevant choices instead of one shared recommendation, with a larger response. Explicit topic and older schedule-selection controls passed. The 13-case suite took 6 ms. Returned bytes measure context size for the fixtures. [Product selection evidence](../rsi/evidence/guided-metered-product-lesson-scope.json)

The optional lesson byte cap matched all 100 independent exact JSON selections. The uncapped list fit eight of the same budgets, and 92 capped results were smaller. The controls covered non-ASCII characters and route mappings after an omission. Ordinary uncapped retrieval added zero serialization calls. The suite took 8 ms. The cap covers the standalone list and does not measure token use. [Byte budgeting evidence](../rsi/evidence/bounded-serialized-lesson-context.json)

Wrangler discovery now reports queue producers, consumers, and explicit batch and retry controls across JSON, JSONC and TOML. Queue-only reports selected relevant guidance. The mixed fixture retained its existing R2 and telemetry evidence, and declared names stayed private. Thirteen controls took 15 ms and read the same source files as the baseline. Counts describe declarations and cannot establish deployed settings or billed activity. [Queue discovery evidence](../rsi/evidence/wrangler-queue-declaration-evidence.json)

An offline Cloudflare Queues importer preserved 1.25 million estimated operations and 16 million operation bytes from a synthetic ungrouped export. Billed account usage stayed unknown. Sixteen controls took 1 ms and covered explicit zero, fractions, a generic row count, partial errors and redaction. Use the billed dashboard to establish charges independently. [Queue analytics evidence](../rsi/evidence/cloudflare-queue-analytics-evidence.json)

An optional grouped query separates estimated reads, writes and deletes. One fixture had 150,000 fewer grouped operations than the ungrouped estimate and one had 100,000 more. Partial values, unrecognized actions, and possible truncation left the residual unavailable. The 17 controls took 1 ms and preserved the ungrouped report. [Queue attribution evidence](../rsi/evidence/cloudflare-queue-action-attribution.json)

The website pricing test now follows the displayed Workers profile and retrieval date. Three unrelated pricing changes no longer caused failures. The revised test caught date drift in the public page and simulator metadata, plus a rate difference that float conversion had hidden. The runnable JavaScript was identical. Eleven controls took 16 ms, and the local project subpath served the updated metadata. [Website pricing evidence](../rsi/evidence/site-relevant-price-provenance.json)

For grouped route traces, Frugal looks up one shared lesson set. The four-route fixture used one lookup instead of four and returned 378 bytes instead of 1,506. Mixed-provider and mixed-schedule inputs retained every expected lesson. The single-route report was identical and invalid batches made zero lookups. The byte counts measure serialized output from the fixture. [Evidence](../rsi/evidence/batch-trace-guidance.json)

An exact bundle allocation under the same byte cap covered 335 first-choice routes across 100 generated batches, up from 328 with greedy packing. It matched the independent exhaustive selection in all 100 cases. With the same limit of 876 lesson bytes, one fixture went from three to four covered routes while using 270 bytes. The capped search only rearranges already selected route lessons. Uncapped results stayed identical. [Coverage evidence](../rsi/evidence/route-lesson-coverage-packing.json)

In a separate 12-repeat local profile, uncapped retrieval was approximately 11.4 µs before and after. The three-to-four route fixture rose from 21.6 to 27.9 µs while emitting 606 fewer lesson bytes. The 16-route profile went from 191.7 to 215.5 µs and covered two extra routes. It used 48 more bytes, within the original cap. These samples measure local CPU time and serialized lesson bytes. They leave billed agent tokens and net savings open. [Profile and samples](../rsi/evidence/route-context-local-profile.json)

```sh
python3 benchmarks/rsi_route_context_allocation.py --anchor cb538fa --baseline 6c4b345
python3 benchmarks/profile_route_context.py
```

## Comparable measured windows

A 12-hour run previously looked cheaper than a 24-hour baseline. The optional measured window gate rejected the comparison and retained the absolute cap result. It accepts equal spans in duration mode and requires the same UTC endpoints in exact mode. Missing windows stay unknown and demand matching still applies. [Evidence](../rsi/evidence/measured-window-match.json)

## Counting reused evidence once

One 10 ms report can support two decisions. The summary previously counted that as two runs and 20 ms. It now preserves both decisions and counts the report once by checksum. Conflicting durations stay unknown. The quick audit also detects recorded times that differ from the evidence. [Evidence](../rsi/evidence/reused-evidence-time.json)

## Loading verification only when needed

The routine RSI entry script fell from 49,347 to 21,591 bytes after the pinned verifier moved to a lazily loaded module. Five command outputs remained identical. Only the deep audit loaded the verifier in those controls. [Evidence](../rsi/evidence/lazy-rsi-verification.json)

## Weekday context for anomalies

For qualified weekly patterns, the forecast now compares the latest complete day with earlier occurrences of the same weekday. The routine weekend peak no longer looked unusual in that extra comparison. Both real spikes were still flagged, and all six ordinary reports were unchanged. [Evidence](../rsi/evidence/weekday-anomaly.json)

## Pricing effort in sensitivity tests

The unbilled-metrics fixture needed one quote instead of 19. Frugal reuses the baseline only when all billed inputs agree, including their decimal representation. The eight frozen reports were identical. Named scenarios retained independently mutable price reports. [Evidence](../rsi/evidence/sensitivity-quote-effort.json)

## A shared pricing date for multi-scenario reports

A simulated midnight rollover gave the expected and stress scenarios different tariff freshness labels and hid two of three forecast budget crossing dates. After capturing the local date once, all seven reports matched the stable-clock baseline. Explicit-date and unpriced controls made zero clock reads. [Evidence](../rsi/evidence/consistent-pricing-clock.json)

## Projected usage checks without a catalogue

Two projected workload files each contained four scenarios. A check on request counts went from one catalogue read and eight quotes to zero of either, with the same result. The request gate still ran when the catalogue or plan was unavailable. The three monetary controls and the explicit pricing override continued to price their workloads. [Evidence](../rsi/evidence/meter-only-policy.json)

## Price the scenario the policy uses

In a fixture with 20 named scenarios in each of two workload files, a monetary gate went from 42 quotes to two. All ten control reports matched, including unknown usage, an invalid tariff, arithmetic failures in unselected scenarios and the full estimate. Full estimates still price all scenarios. [Evidence](../rsi/evidence/selected-policy-scenario.json)

## JavaScript queries inside repeated work

Counting calls at two request sizes confirmed eight repeated-query cases. The detector found all eight, up from three. False positives fell from five to one. The remaining false positive is a query inside a deferred function that the fixture never calls. The detector uses bounded lexical inspection and warrants validation with local counters. The independent Ambleout route replay still passed its original controls. [Evidence](../rsi/evidence/javascript-iteration.json)

The next 14-case replay found seven previously missed unbraced loops, including `for await` and expressions on the following line. One-time setup and requests after the loop stayed quiet, including when JavaScript inserted a semicolon. The guarded unbraced example still needs analysis. [Evidence](../rsi/evidence/javascript-unbraced-loop-work.json)

A 19-case follow-up found five false alarms from unused local arrows and removed all five while preserving ten measured repeated operations. A nested iterator, an unused call chain, and a function assigned to a hoisted variable still produce conservative signals. The standard Node fixture reported the same six findings. An alternating synthetic stress replay of 256 referenced closures increased the median scan from 2.61 ms to 3.83 ms. [Closure evidence](../rsi/evidence/unused-loop-closure-signal.json)

The timer detector now checks the registered inline callback. It removed six false positives from setup, adjacent statements and unused work, recovered two callbacks with earlier statements, and placed the two-timer finding on the correct line. Eighteen controls ran with local stub timers in 28 ms. Named callbacks and overlong bodies still require separate investigation. [Timer evidence](../rsi/evidence/javascript-timer-callback-scope.json)

Necessary literal checks cut regex passes from 1,200 to 400 on the mostly irrelevant full scan and from 1,255 to 449 on the mixed scan. All fourteen full and brief reports matched exactly. Across three alternating runs, median full scan time fell from 57.5 to 12.3 ms for irrelevant files and 56.4 to 11.1 ms for mixed files. The dense full scan rose from 50.5 to 55.5 ms and its brief scan held near 34 ms. [Matcher evidence](../rsi/evidence/javascript-negative-source-fast-path.json) · [Alternating local timings](../rsi/evidence/javascript-negative-source-fast-path-timing.json)

The file-level precheck kept all sixteen full and brief reports byte-identical. A mixed scan masked two files instead of 82, and eight large files without supported markers fell from 26.4 to 2.0 ms in the recorded local run. The dense scan kept all sixteen masking passes and took 49.0 versus 44.8 ms in that run. Frugal still reads candidate files and retains path-based middleware, schedule and graph signals. [File precheck evidence](../rsi/evidence/javascript-marker-free-files.json)

Supabase reads and selected mutation chains can request every column with an empty `.select()`. The scanner now traces supported local SDK bindings and flags that default. Eight new findings appeared across nineteen controls. Narrow, DOM, shadowed and unrelated calls stayed quiet. A synthetic stub serialized the wide response to 4,137 bytes and the ID-only response to ten bytes. The recorded local suite took 39 ms. [Projection evidence](../rsi/evidence/supabase-implicit-column-projection.json) · [Supabase select API](https://supabase.com/docs/reference/javascript/select) · [Mutation projections](https://supabase.com/docs/reference/javascript/using-modifiers-select)

Four confirmed Supabase HEAD reads no longer trigger wide-row transfer findings. Dynamic, overridden and mutation options kept their original findings, as did a real wide query sharing a source line with a HEAD request. Seventeen controls took 42 ms locally. The mock HEAD sent zero row bytes while the GET and mutation responses each sent 2,079 bytes. Count-only reads can still consume database resources. [Bodyless read evidence](../rsi/evidence/supabase-head-projection-parity.json) · [Supabase query builder](https://github.com/supabase/supabase-js/blob/master/packages/core/postgrest-js/src/PostgrestQueryBuilder.ts)

Frugal now flags wildcard selection inside supported literal Supabase embeds. Eight positive and twelve negative controls retained the previous Node scan and other findings. The synthetic nested response changed from 2,092 to 31 bytes for one related row and from 16,603 to 115 for eight, with the same parent and child IDs. The recorded suite took 46 ms. Exact costs depend on the real relationship and consumers. [Embedded projection evidence](../rsi/evidence/supabase-embedded-wildcard-projection.json) · [PostgREST embedding](https://docs.postgrest.org/en/stable/references/api/resource_embedding.html)

Exact Supabase read counts now get a separate database-work finding even when they omit the response body. Six literal controls detected the count and preserved every prior projection result. PostgreSQL 14.20 examined all 20,000 rows for an unindexed count and one row for an indexed lookup. After a controlled data change, the plan estimated 300 matches and the exact query found 10,100. The suite took 2.1 seconds including its disposable local database. Earlier projection suites fix their own finding sets and can be reproduced from their recorded candidate revisions. [Count evidence](../rsi/evidence/supabase-exact-count-cost-signal.json) · [PostgREST count modes](https://docs.postgrest.org/en/stable/references/api/pagination_count.html#counting)

A sanitized plan import reported 20,000 observed scan visits and one output row for a local count query. Synthetic controls preserved repeated scan work, kept missing observations unknown and read inclusive buffers once. The 14-case suite took 1.3 seconds including local PostgreSQL startup. The report records approximate scan work and leaves provider charges outside its scope. [Plan evidence](../rsi/evidence/postgres-execution-plan-evidence.json)

A partial index reduced the scan-visit proxy from 20,000 to 200 while both query results returned the same count of 200. The measured policy accepted the indexed plan and failed the reverse comparison. Changed or unavailable outputs, a different workload, invalid fingerprints, planned-only evidence, missing scan observations and absent costs could not satisfy their checks. Nine controls took 1.6 seconds in the recorded local run. [Policy evidence](../rsi/evidence/postgres-plan-policy-proxies.json)

The same index also made some writes more expensive. In three alternating local comparisons, 100 qualifying inserts generated 13,100 to 13,910 write-ahead log bytes instead of 6,700. With 20 qualifying inserts in each batch of 100, the log grew to 7,980 bytes. When all inserts fell outside the index predicate, both versions generated 6,700 bytes and the indexed table still touched more buffers. Full table contents matched. The index occupied 16 to 32 KiB, and the tested read touched two shared buffers instead of 109. The 1.5-second suite rejected a workload-independent improvement. It measured resource use on local PostgreSQL, with no provider charges. [Matched write evidence](../rsi/evidence/postgres-read-only-index-benefit.json) · [PostgreSQL indexes](https://www.postgresql.org/docs/current/indexes-intro.html)

Frugal now imports root execution log counters when captured. In the local replay, a no-growth policy rejected the indexed write at 13,100 bytes against 6,700, with the same fingerprint of the stored rows. Missing and explicitly zero counters remained distinct. The suite covered nine scenarios in 978 ms, including PostgreSQL startup. [Measured write policy evidence](../rsi/evidence/postgres-plan-write-evidence.json)

## Overlapping reports can recover usage

Two overlapping reports with 30 and 50 requests imply 50 to 80 requests overall. Adding a comparable reading of 20 in their common period yields exactly 60. Gaps, contradictions and cross-scope exports remained distinct, and decimal precision was preserved. All 80 synthetic trials matched an independent enumeration, including 15 contradictory cases. The bounded 100-meter case also passed. The opt-in mode took 73 ms for the complete local suite. Recovered totals depend on the attached sources and their reporting definitions. [Window evidence](../rsi/evidence/overlapping-meter-window-bounds.json)

Disjoint windows now use direct arithmetic. For 100 meters across 40 fragments, graph passes dropped from 200 to zero and the local median of 11 runs dropped from 43.9 to 4.3 ms across the two revisions. All 13 reports were byte-identical. Overlaps still use the constraint solver. [Reconciliation work evidence](../rsi/evidence/disjoint-window-solver-bypass.json)

An explicit surrounding window can recover a smaller period from an enclosing report. The local fixture resolved 50 requests from a total of 80 and exterior readings of 10 and 20. Weaker evidence gave a range of 30–70. Exterior-only reports left the target unavailable, and conflicting reports with the same scope prevented a match. An independent enumeration matched all 80 seeded cases, compared with 33 when the surrounding data was unavailable to the solver. The suite took 10 ms. [Surrounding window evidence](../rsi/evidence/surrounding-window-meter-evidence.json)

An opt-in measured resource cap can now use bounded evidence. Every feasible value must satisfy the same rule for a pass. When the range crosses a limit, Frugal leaves the decision unknown. The 19 ms local suite matched 100 enumerated exact-value comparisons and 28 focused controls, including reserves, expiring exceptions, tiny decimal differences and a missing required output digest. [Bounded policy evidence](../rsi/evidence/bounded-physical-usage-gates.json)

The same gate can consume a reconciliation export directly. A 30–70 request range passed a cap of 70, was unknown against 60, and violated a cap of 29. Complete coverage of the requested meters still left a monetary rule unresolved without an invoice. Fourteen CLI controls took 1.3 seconds in the recorded local run. [Export-to-policy evidence](../rsi/evidence/reconciled-usage-policy-export.json)

Frugal can suggest a single reviewed export that determines the remaining total. For 30 and 50 over two overlapping periods, the common-window reading resolves the target as 80 minus that reading. For two disjoint known fragments with a total of 12, an exact gap reading resolves the target as 12 plus that reading. Across 80 seeded trials, 127 suggested formulas matched 1,913 feasible assignments. The local evaluation took 11 ms. Effort is supplied by the caller. The suggestions use existing exact window relationships and can miss readings that would merely tighten the range. [Identifying window evidence](../rsi/evidence/identifying-meter-export-window.json)

With a cap of two additional readings, two small exports resolved the same synthetic target at 2 versus 9 caller-assigned effort units. With a cap of one, the plan chose the full export. The 21 ms local suite matched exhaustive option sets across all 80 seeded trials, including 40 cases where a plan applied. This compares specified effort and exact relationships. It leaves the real cost and availability of exports for the caller to establish. [Collection plan evidence](../rsi/evidence/least-effort-meter-measurement-plan.json)

Checking bounds first preserved all 100 seeded release decisions. It skipped evidence collection in 12 cases, below the frozen 20-case threshold for recommending the workflow broadly. In the simulated comparison, 63 planned reads fell to 51 and caller-assigned effort fell from 339 to 283. A full-period strategy used 59 reads and 531 effort units. Missing outputs, an unavailable source and missing invoice evidence could still block the decision. The local suite took 37 ms. Evaluate collection cost and the decisions it can change before adopting a standard sequence. [Collection experiment](../rsi/evidence/decision-first-usage-collection.json) · [Value of information](https://doi.org/10.1287/deca.2024.0187)

## Route studies can share their evidence

Bundle retrieval reproduced first-choice lessons from individual route requests across 60 seeded mixes and ten named controls. Sixteen similar traces went from 8,224 to 1,307 JSON bytes and from 16 lesson rankings to one. A five-route scan fixture went from 2,584 to 1,273 bytes. Three unrelated routes grew from 1,457 to 1,555 bytes because of the assignment map. The suite took 23 ms locally. Agent token overhead still needs a separate measurement. The initial ranking gave one unscheduled route a schedule-specific lesson, which motivated a separate eligibility trial. [Route bundle evidence](../rsi/evidence/route-balanced-lesson-retrieval.json)

Topic prerequisites corrected that route's lesson. Three routes in the same deployment received advice suited to legacy Cron, Beta Schedules and ordinary database access respectively. Seventeen controls covered manual topics, unsupported source text, rejected advice and broad discovery. Interim protocol corrections used only the pre-change readings. The final pinned comparison took 6 ms. Reproduce the older bundle decision from its recorded candidate revision when inspecting its historical ranking. [Scoped topic evidence](../rsi/evidence/trace-specific-lesson-eligibility.json)

## Cache costs depend on the order of requests

The warm estimate expected 40 origin reads across 1,000 requests after reuse. The cold replay needed all 1,000 at every tested capacity. At 20 cached objects, two traces with the same key frequencies needed 40 reads when grouped and 1,000 when cyclic. The capacity tool matched the independent replay in every valid case and rejected five invalid controls. Processing 20,000 requests at 16 sizes took 33.6 ms locally in the recorded run. These are modeled origin counters under a cold-start LRU policy. [Evidence](../rsi/evidence/cache-capacity-replay.json)

With a five-second expiry in a timed fixture, the two-slot cache needed six origin reads instead of two because demand arrived in ten-second waves. An early expiry saved one origin read in a separate eviction case by retaining a fresh entry. Seven valid timed fixtures and 120 seeded traces matched a separate reference implementation. A local input at the 20,000-request and 16-capacity limits took 57 ms. The untimed report retained its earlier format and result. [Expiry evidence](../rsi/evidence/timed-cache-replay.json)

A cache limited by stored bytes can now replay footprints independently of transfer. In one fixture, a 6-byte cache bypassed a 10-byte object and needed four origin reads. The 10-byte cache admitted it, evicted both hot objects, and needed eight reads. All twelve controls and 120 seeded comparisons passed. A local run with 20,000 requests and 16 byte capacities took 103 ms. [Byte-capacity evidence](../rsi/evidence/byte-capacity-cache-replay.json)

At the same 10-byte capacity, an admission limit reduced eight reads to four on the pollution trace. The same limit raised reads from one to twelve for a repeatedly requested large object. A third trace saved one read while increasing transfer from 1,004 to 2,002 bytes. Sixty seeded replays matched the independent cache. [Admission evidence](../rsi/evidence/weighted-cache-object-admission.json)

Idle expiry reduced three reads to one in a hot trace under the same five-second deadline. Its oldest hit was 12 seconds past the original write. An explicit invalidation reduced that age to six seconds. Twelve controls and eighty seeded cases matched the independent calculation. A separate local five-run comparison of a cold trace with 20,000 requests and 16 capacities took 604 ms with idle age tracking versus 318 ms with write expiry. [Idle expiry evidence](../rsi/evidence/cache-idle-expiry-replay.json)

A ten-second write-age bound reduced the hot trace's oldest hit from twelve seconds to nine and increased origin reads from one to two. In a different trace, removing the old object preserved a fresh entry and saved one read. Twelve controls and eighty seeded replays passed, including equal deadlines and cases where the idle deadline had already passed first. [Age-bound evidence](../rsi/evidence/cache-absolute-age-cap.json)

When several capacities can hold every admitted object, Frugal can reuse one replay. The byte bound also rules out changes in physical oversize classification. The largest fixture used one replay instead of sixteen at 20,000 requests, with the same serialized data. Local elapsed time in that comparison fell from 80.0 to 8.7 ms. Smaller cases had mixed timings, and 300 generated traces matched separate capacity runs. [Reuse evidence](../rsi/evidence/reuse-full-footprint-cache-capacities.json)

On a sparse trace, expiring entries at their deadlines retained 40 byte-seconds versus 110 for request-triggered cleanup, with identical origin work. Sixty seeded traces matched a per-second reference, and a trillion-second gap exercised exact interval arithmetic without replaying each second. The complete local suite took 10 ms in the recorded run. These are occupancy estimates. Actual charges depend on the provider's tariff and cleanup behavior. [Residency evidence](../rsi/evidence/timed-cache-residency-accounting.json)

An end-to-end comparison rejected using origin read counts alone to predict costs. Halving reads put the same trace at $3.50 with eager expiry and $5.00 with later cleanup, versus $4.00 without cache. Lookup and write charges moved the eager version to $4.50. Included storage changed the deferred version to $2.75. Ten controls matched their frozen expectations, including a mixed workload, unavailable transfer, stale rates and mismatched demand. The 2 ms local experiment used synthetic tariffs. [Cost evidence](../rsi/evidence/cache-retention-cost-inversion.json)

With the same total cache capacity, two independent scopes needed two origin reads instead of one for a shared hot key. In a mixed trace, isolation protected hot keys from unrelated churn and cut reads from ten to six. Local request-triggered cleanup retained 60 versus 40 byte-seconds in a sparse workload. Fourteen controls included sixty seeded compositions and a 64-scope trace, and the recorded local suite took 72 ms. The replay uses assumed routing, one shared clock, and no inter-cache coordination charges. [Scope evidence](../rsi/evidence/partitioned-cache-scope-replay.json)

An unequal split calibrated to stable traffic reduced the synthetic bill from $13 to $3. When reuse moved to the other scope, it raised the bill from $3 to $13. Under higher storage prices the same split cost $56.50 versus $49 for equal capacity. Six replay controls took 1 ms locally. Frugal recorded the transfer rule as rejected and left production configuration untouched. [Allocation holdout evidence](../rsi/evidence/transferable-cache-scope-allocation.json)

The paired frontier now optionally compares each feasible design with the best value it could achieve in each scenario. In a two-scenario fixture the balanced design had a worst cost gap of $5, versus $15 for direct serving and $10 for the cache-heavy design. Adding a low-cost peak reference switched the winner. Fourteen controls included fifty independent rational-arithmetic comparisons, and the local suite took 6 ms. [Frontier evidence](../rsi/evidence/scenario-regret-frontier.json) · [Planning under uncertainty](https://arxiv.org/abs/2203.01420)

The optional sensitivity report found that removing the peak-cost reference restored the hybrid choice. The quiet-only and busy-only scores pointed to different choices while keeping all original limits. Fifteen controls, including fifty seeded cases and 200 alternatives, matched independent recomputation in 19 ms locally. [Sensitivity evidence](../rsi/evidence/scenario-regret-dependence.json)

## Measure overlapping work and its latency cost

Sharing a twelve-request burst reduced modeled origin starts from twelve to one. The disjoint trace avoided none. Sharing a slow first response saved two origin starts, but two users waited longer and the largest delay was 185 ms. The seven valid cases and 120 seeded cases matched the independent scheduler. A 20,000-request local input took 14 ms. Use this to compare only work the application has verified can share a result. [Overlap evidence](../rsi/evidence/coalescing-overlap-replay.json)

A fixed 20 ms wait brought the slow example's largest additional delay down from 185 ms to 20 ms, at the cost of both saved starts. A separate bounded burst kept eleven savings and needed no fallback. An origin call that finished after the shared response was still counted. Eleven frozen controls and 120 seeded cases checked the result against an independent scheduler. The bounded replay at 20,000 requests took 93 ms in one local run. [Wait budget evidence](../rsi/evidence/coalescing-wait-budget.json)

Given a modeled extra-latency limit, Frugal now selects the shortest wait that achieves the minimum origin starts. It chose no sharing for the slow example at 20 ms and a 10 ms wait for the fixture whose work savings plateaued at 10–12 ms. Sixty seeded cases matched an exhaustive search. In a separate local trace at 20,000 requests, median runtime was 26.5 ms with selection and 14.6 ms without it. Both measurements use fixed replay durations. [Selection evidence](../rsi/evidence/coalescing-latency-constrained-selection.json)

Worker-local replay attributed four starts to a burst that needed one start in a single sharing scope. Another trace with uneven durations needed two starts locally versus four under one scope, with up to 90 ms of extra wait. The modeled 10 ms limit selected standalone for worker-local sharing in that second trace. Twelve controls and forty seeded workloads matched independent replays. [Worker evidence](../rsi/evidence/instance-local-coalescing.json)

### Rejected transfer of calibration waits

A wait chosen on one trace exceeded the additional latency allowance on three of eight holdouts. When followers became faster, it still saved eleven calls and added 37 ms against a 5 ms allowance. A fixed wait equal to the allowance met the latency cap on all eight modeled holdouts, though it lost savings on stable traffic. Two other holdouts also used fewer calls with the fixed wait than with the calibration choice. Timing and work locality both matter when testing a policy on traffic it has yet to see. [Held-out evidence](../rsi/evidence/transferable-coalescing-wait.json)

## Target the changed entries and verify freshness

A 90-request local replay at a 30-object cache size needed 32 origin reads and 1,235 bytes after targeted invalidation, compared with 90 reads and 3,483 bytes after full clears. Every response stayed fresh in both cases. The full-catalogue and all-cold workloads saved zero reads. Invalidating the wrong items produced the same origin totals as the correct targets and served three stale responses. Check returned content as well as resource use. [Evidence](../rsi/evidence/cache-invalidation.json)

With the same three-second deadline, the version-check prototype reduced full reads from six to one and origin body bytes from 6,150 to 1,025 in the stable replay. It added five version checks. The synthetic tariff put it at $1.70 versus $6.20. On sustained changes it raised modeled cost from $7.20 to $7.70, and with expensive checks it raised cost from $6.20 to $7.45. The 60 seeded traces using a current version source matched the full reloads' responses and freshness. Eleven local controls took 13 ms. [Refresh evidence](../rsi/evidence/bounded-cache-version-refresh.json)

When an invalidation was missing, the current version source matched the full-reload replay's two stale responses and one second of exposure. A source that returned one outdated version increased that to five responses and four seconds. Reload on an unavailable version and rely on equality only when the source provides the required consistency. The experiment ran serially and used synthetic rates. [Message order and duplicate delivery](https://docs.aws.amazon.com/AmazonS3/latest/userguide/notification-how-to-event-types-and-destinations.html) · [HTTP cache validation](https://www.rfc-editor.org/rfc/rfc9111.html#section-4.3)

A second prototype used a small reserve for optional version checks in each aligned window. Each check draws its upper estimated charge. A confirmed reuse credits the lower estimated cost of the avoided full read. During churn, extra cost fell from ten to six synthetic units across three windows, with two as the worst window's increase. The budgeted version kept the stable replay's entire saving and recovered only part of the saving after churn ended. Across 80 generated cases, responses matched and extra cost stayed within the bound in every window when prices were conservative. Thirty-six cases cost less than full reloads. One deliberately understated probe price raised the actual extra cost to eight units in a window with a reserve of two. Nine controls took 37 ms. [Budget evidence](../rsi/evidence/bounded-cache-probe-exploration.json)

## One date for quotes and policy exceptions

A projected regression went unknown when identical tariffs were read on both sides of midnight. A separate check also denied an exception that was valid when the check began. The same local date now applies to both quotes and the exception. All six controls matched their stable-clock reports, including an already-stale price. [Evidence](../rsi/evidence/policy-clock.json)

## Group runtime reservations

For 96 ready jobs, groups of 16 reduced SQLite transactions from 96 to six. The median of five local runs was 3.6 ms versus 43.5 ms. The parallel fixture hit both configured ceilings with zero overshoot, and a conflicting group rolled back all new reservations. In a separate local PostgreSQL run, three instances admitted 10 of 50 attempts in groups of five, also with zero overshoot. Timing across real databases and contention from ordinary requests still require measurement. [SQLite evidence](../rsi/evidence/batched-admissions.json) · [Local PostgreSQL evidence](../benchmarks/postgres-batch-results.json)

Grouped admissions now share one history read. For a group of 32 fresh or duplicate requests, lookups fell from 32 to one in SQLite and PostgreSQL. Four replaying groups used four lookups instead of 32, with eight admissions and 24 duplicates in both runs. Eighteen controls checked rollover, retry timing, conflicts and budget state. The suite took 1.2 seconds including a disposable PostgreSQL server. The measured saving is in database statements. [History lookup evidence](../rsi/evidence/batched-admission-history-lookup.json)

Persisting grouped reservations also reduced 32 insert statements to one on both backends. The fallback fixture retained six admissions, two deferrals, one duplicate and the same two-dimensional state. A forced cycle-update failure left no new receipts, and reopening admitted the same four keys. The 22-case local trial took 1.4 seconds. Earlier lookup-only results retain their own recorded revision for comparison. [Grouped reservation evidence](../rsi/evidence/grouped-admission-reservation-writes.json)

For 96 completed jobs, settling groups of 16 reduced transactions and budget reads and writes from 96 to six. The median of five serial runs was 2.7 ms versus 39.0 ms in the recorded SQLite comparison. All nine controls preserved receipt accounting, including duplicate replay and an overrun offset by another refund. Unknown or conflicting receipts rolled back the whole group. A generated module and a separate local PostgreSQL replay also passed. [SQLite settlement evidence](../rsi/evidence/batch-budget-settlement.json) · [PostgreSQL evidence](../benchmarks/postgres-settlement-results.json)

Settlement now shares one receipt read per group. A batch of 32 completed or already settled receipts needed one lookup, compared with 32 before. Four concurrent groups used four lookups instead of 32. SQLite and PostgreSQL matched persisted state across 20 controls, with rollback, old-cycle receipts and overrun freezes included. The local suite took 1.0 seconds, including PostgreSQL startup. [Receipt lookup evidence](../rsi/evidence/batched-settlement-receipt-lookup.json)

Grouping verified receipt writes reduced 32 statements to one in SQLite and PostgreSQL. The mixed fixture kept six different actuals and the same two-dimensional cycle total. A forced failure between the receipt changes and the cycle update rolled back all six changes after reopening either store. All 24 controls passed in 1.2 seconds locally. The number of durable rows is separate from the statement count. The earlier lookup-only trial can be reproduced at its candidate revision to see the pre-grouping write counts. [Grouped settlement write evidence](../rsi/evidence/grouped-settlement-receipt-writes.json)

A full lifecycle comparison of 48 jobs in groups of 16 included five alternating runs per runtime and workload. Fresh PostgreSQL work fell from 252 to 72 ledger statements, including all 48 database clock reads, and the local median fell from 20.5 to 16.4 ms. Fresh SQLite work fell from 204 to 24 statements at nearly the same wall time, 2.9 and 2.8 ms. Replayed groups used six statements instead of 96 on either backend. Single-request statements, outputs, and all settled rows matched. The suite took 10.1 seconds including all local comparisons. Counts cover statements under the ledger lock. [Full lifecycle evidence](../rsi/evidence/batched-ledger-lifecycle-overhead.json)

The batch replay compares grouping work and waiting for the same ready jobs. Eight arrivals in two bursts needed two groups instead of eight, with at most 3 ms of simulated grouping delay. Sparse arrivals still needed three groups and each waited 5 ms. A ready burst gained no groups from waiting for its final partial group. The 43 ms local suite matched the minimum FIFO group count in all 100 enumerated cases and handled a 20,000-job trace. The wait measures batch formation alone. [Batch delay evidence](../rsi/evidence/deadline-aware-ledger-batch-replay.json)

A group-count target now finds the least global wait on the same trace. The two-group burst needed just 3 ms, and an already-ready trace met its target with zero delay. The sparse two-group goal stayed unreachable. All 90 small cases matched exhaustive search. The trillion-millisecond span used 42 schedule evaluations, and the local suite took 61 ms including the 20,000-job case. [Minimum wait evidence](../rsi/evidence/minimum-batch-wait-cap.json)

In-flight limits also share their reads within a locked admission group. A backlog of 32 attempts used one count instead of 32 and admitted the same two jobs. A mixed-operation fixture used three counts instead of 22. Counts reset every transaction, so a settlement released capacity for the next group. The ten SQLite controls preserved decisions, and three local PostgreSQL workers admitted exactly seven while the budget allowed ten. [SQLite evidence](../rsi/evidence/batch-in-flight-counts.json) · [PostgreSQL evidence](../benchmarks/postgres-in-flight-results.json)

A subsequent 32-item group used one budget-row read and one write, down from 32 of each. Nine controls preserved decisions, receipts, cycle boundaries, settlement and rollback. Duplicate-only and expired groups still make no budget-row query. [Budget query evidence](../rsi/evidence/batch-budget-state.json)

## Match observed output alongside resource use

Both cache candidates passed the 35-read gate with 32 origin reads. The measured output check accepted the fresh responses and rejected the stale ones. It also rejected missing evidence, including when a separately approved numeric exception applied. The local replay supplies evidence for the responses it checked. [Evidence](../rsi/evidence/measured-output-match.json)

## Trace legacy scheduled work to source

The static scan linked six configured Vercel cron declarations in the unambiguous Next.js fixtures. Dynamic, ambiguous, private-query and customized routing cases stayed unresolved without copying the configured URL. All 13 fixtures kept their original brief reports and source read counts. The old compact-report experiment still reproduces at its recorded commit. Its full-report fixture now includes the intended cron counts. [Evidence](../rsi/evidence/static-cron-attribution.json)

## Keep the active experiment history bounded

Five older decisions and five overlapping lessons moved out of the active files after all 59 evidence records passed a deep audit. The 54 retained records also passed after archival. Evidence and the full previous entries are still in Git. Use `git show 545268c:rsi/state.json` or `git show 545268c:rsi/knowledge.json` to recover the archived entries.

## Distinguish static Vercel Schedules from cron

The beta fixtures found two direct HTTP targets and one private function source that could reach Postgres. Ambiguous build identifiers, missing or multiple triggers and targets in another service stayed unresolved. Queue declarations and SDK use stayed separate from source-linked tasks. All 12 fixtures preserved source reads and legacy cron links. [Evidence](../rsi/evidence/vercel-beta-schedules.json) · [Vercel Schedules configuration](https://vercel.com/docs/schedules/configuration)

## Reconcile grouped route observations

In the synthetic 1 GB sample, the ranked routes explained 0.8 GB and left 0.2 GB unattributed. The parser compared native units first, so rounding individual CPU values could not create an artificial discrepancy. It withheld shares where grouping or scope conflicted and kept all results separate from billing. [Evidence](../rsi/evidence/vercel-group-attribution.json) · [Vercel grouped query options](https://vercel.com/docs/cli/metrics)

## Bound changes when ranked routes disappear

A route that dropped out of the later ranked list had an observed decline between 650 and 700 bytes in the fixture. The lower and upper bounds account for up to 50 unassigned bytes in the later window. Another route's interval crossed zero in a separate replay, so the direction stayed unknown. Matching explicit zeros, missing totals and rejected windows each had their own controls. The method reports observed changes and leaves billing and causal claims to separate evidence. [Evidence](../rsi/evidence/route-change-bounds.json)

In a separate replay, a verified exact descending ranked list narrowed an absent route's change from −150–400 bytes to an increase of 350–400 bytes. Approximate and count-based rankings left the bounds unchanged. The tie case still allowed zero change. All 11 controls preserved their default reports when ranking metadata was absent. [Exact ranking evidence](../rsi/evidence/route-rank-tail.json) · [Vercel ranking options](https://vercel.com/docs/cli/metrics#query-fields)

## Read the lessons for a scheduled task

Recognized schedule counts, route traces and SDK signals selected scheduling lessons in six fixed controls. The largest fixture result was 600 bytes. Malformed and ordinary reports kept their prior results. On the larger checked-in TypeScript fixture, other useful topics still outranked scheduling in the whole-repository result. The follow-up checks how explicit interest and narrow traces should affect ranking. [Evidence](../rsi/evidence/schedule-memory.json)

The follow-up kept the broad repository result and prioritized the scheduler lesson when explicitly requested or when the input was a narrow scheduled route trace. A single explicit lesson on the larger fixture went from 790 to 960 bytes. The benefit was relevance. Neither agent tokens nor engineering time were measured. [Focused retrieval evidence](../rsi/evidence/specific-memory-priority.json)

## Load checkpoint dependencies only for writes

Help, planning, summaries and both audits ran without loading SQLite or temporary-file replacement code. Planning and summaries also passed with SQLite deliberately unavailable. A blocked write returned an error and left the checkpoint unchanged. The median of five isolated summary runs went from 45.1 to 39.2 ms on this machine. Historical recorder benchmarks still use their pinned fixtures and module layout. [Evidence](../rsi/evidence/lazy-rsi-write-backends.json)

## Reuse positive Git ancestry across an audit

The 61-decision audit cut Git subprocesses from 242 to 62. Shallow, malformed and unavailable history retained native checks. Rehashed tree, reversed and missing candidates still failed. One standalone candidate run was slower. Five subsequent alternating runs per version with the same pinned checkpoint returned medians of 1,131 ms and 367 ms. [Evidence](../rsi/evidence/bounded-audit-ancestry.json)

For 58 reviewed decisions, deep audit now reads immutable inputs in one content batch after one size-check batch. Total Git commands fell from 80 to 24. The recorded full audit took 895 ms before and 443 ms after. Eleven controls preserved all decisions across changed evidence, missing and oversized objects, unavailable batch reads, a lower prefetch budget and small audits. The prefetch limits total blob contents to 4 MiB. Full verification still checks each working file against its pinned version. [Audit batching evidence](../rsi/evidence/audit-shared-pinned-blobs.json) · [Git batch output](https://git-scm.com/docs/git-cat-file#_batch_output)

The audit stays local in a partial clone. The old audit fetched two missing objects in the file-transport fixtures. The new audit reported incomplete pins with zero transports and zero new pack files. An older Git behavior simulated by omitting the no-lazy-fetch variable spawned one fetch attempt, which the transport restriction stopped locally. Complete, hydrated, and checksum-only results stayed the same across all six controls. The local suite took 357 ms. [Partial-clone evidence](../rsi/evidence/offline-audit-git-object-access.json) · [Git lazy fetching](https://git-scm.com/docs/git#Documentation/git.txt---no-lazy-fetch)

The same local transport restriction now applies to Git diff discovery. The old name-only diff fetched one missing tree in a tree-filtered clone. The revised scan reported the missing local tree with zero transfers and zero new packs. A blob-filtered checkout, a hydrated base, a nested directory and a broad scan preserved their results. The eight-case local suite took 734 ms. [Diff discovery evidence](../rsi/evidence/offline-discovery-git-diff.json)

New paired benchmark suites can use the checked runner. A local untracked file affected the control's result while its report called the checkout clean. The checked runner flagged that input and an untracked file created during the run. It also refused a missing local Git object with zero transfers, where the control fetched four objects through a local fixture remote. Historical suites retain their pinned runner. Nine controls took 819 ms. The start and end checks follow Git's ordinary ignore rules. [Worktree evidence](../rsi/evidence/checked-frozen-worktrees.json) · [Git status options](https://git-scm.com/docs/git-status#Documentation/git-status.txt---untracked-filesltmodegt)

When several pins lie beyond the first 512 commits, the deep audit can walk from the cut parents within a second fixed budget. In a 61-decision snapshot, 393 additional rows in one command replaced 21 native ancestry commands. All ten controls retained their verdicts, including invalid candidates and unavailable or malformed history. The first recorded full comparison was slower, from 361 ms to 2,386 ms. Six alternating repetitions in separate processes had medians of 244 ms and 114 ms. The reproducible reduction is in subprocess count. The earlier blob batching suite fixes the ancestry command counts at its original revision. [Ancestry evidence](../rsi/evidence/bounded-audit-history-frontier.json) · [All elapsed samples](../rsi/evidence/bounded-audit-history-frontier-timing.json)

A 61-decision clean audit used 159 checked worktree reads instead of 382 and requested 579,686 bytes instead of 1,042,857. The result matched. Reused files were read again before reporting. When a file changed during the replay, the audit retried without reuse, flagged all 54 affected decisions and made 400 reads. Six alternating full CLI runs produced overlapping times, with medians of 135.1 and 133.5 ms. The saved result establishes fewer reads in the clean case. [Shared read and mutation evidence](../rsi/evidence/shared-verified-worktree-pin-reads.json) · [Timing samples](../rsi/evidence/shared-verified-worktree-pin-timing.json)

Deep audit now prepares Git history when the first receipt reaches frozen verification. Four controls with checksum failures, missing files, malformed JSON or an unsupported report version made zero Git calls, down from two each. The clean and mixed controls kept four calls, and quick audit kept zero. Every issue and all 61 receipt checks matched across the seven controls. The paired run took 402 ms. [Deferred preparation evidence](../rsi/evidence/defer-audit-history-until-valid-report.json)

The deep audit now parses the same pinned protocol bytes it compared with the working copy. On the 61-decision checkpoint, it opened protocol files 61 times instead of 122 and read 100,189 instead of 200,378 bytes. Every verdict matched, the modified working copy was still rejected, and checksum-only audit opened no protocol files. The four controls took 217 ms in the recorded run. [Protocol read evidence](../rsi/evidence/single-read-pinned-protocol.json)

A tip-only checkout was rejected for the CI verification job. On a pinned local push and a synthetic pull-request merge, received Git packs fell from about 10.2–10.3 MB to 3.10 MB. Both variants kept the expected tip and reproduced the offline benchmark and example budget gate outcomes. The tip-only checkout passed 65 of 69 unit tests because four checks need immutable historical evidence. Full history remains required for the current job. The experiment used local Git transport and took 5.28 seconds for the paired candidate replay. GitHub runner time and charges were outside the test. Reproduce with `python3 benchmarks/rsi_ci_checkout_depth.py --anchor 8f531ba --baseline 916ae28`. [Full-history evidence](../rsi/evidence/ci-tip-checkout-depth-baseline.json) · [Shallow checkout evidence](../rsi/evidence/ci-tip-checkout-depth.json) · [Checkout options](https://raw.githubusercontent.com/actions/checkout/11bd71901bbe5b1630ceea73d27597364c9af683/action.yml)

The follow-up kept full Git history and filtered old file contents. The local push replay received 3.92 MB of packs including checkout, down from 10.18 MB. The merge replay received 3.93 MB, down from 10.33 MB. Both retained the same commits, passed all 69 tests and reproduced the benchmark and budget outputs with Git transport disabled during verification. The workflow now requests that filter. The 13.45-second candidate replay used local Git transport. Hosted job duration and charges remain unmeasured. Checks that need additional historical file contents may require those objects to be hydrated before verification. Reproduce with `python3 benchmarks/rsi_ci_partial_checkout.py --anchor 57a59e3 --baseline 01d30e4`. [Filtered checkout evidence](../rsi/evidence/ci-full-history-partial-checkout.json) · [Git partial clone design](https://git-scm.com/docs/partial-clone)

The follow-up bounded all 357 working-file comparisons by the verified pin length plus one byte. Both auditors rejected a changed file of the same length. For an oversized fixture, the protocol read dropped from 262,956 to 813 bytes, and the helper read from 266,386 to 4,243. Normal verdicts and returned bytes stayed equal. The seven controls took 2,538 ms in this run, including Git, path instrumentation and the pinned checkpoint audit. The experiment measured read limits and did not establish a wall-clock speedup. [Bounded pin evidence](../rsi/evidence/bounded-worktree-pin-reads.json)

Five older decisions and five overlapping notes moved out of the active checkpoint after 62 records passed deep verification. All 57 retained records passed afterward. Recover the older entries with `git show 983365f:rsi/state.json` or `git show 983365f:rsi/knowledge.json`.

## Preserve exact net value at break-even

A restricted decimal context could round away a one-cent gain. Even the default context rounded a 30-decimal margin to zero. A fixed local context kept net intervals and the stop decision consistent in all nine fixtures. Missing overhead still produced a request for more evidence. The deliberately extreme values test numerical boundaries. [Evidence](../rsi/evidence/net-value-precision.json)

With two matched traffic scenarios, the projected net range was $20 to $210. Crossing the quiet and busy cost estimates had produced −$690 to $920. Mixed or unknown net outcomes still require evidence, and the legacy result is unchanged. Thirteen local controls took 1 ms in the recorded run. The range applies to the supplied scenarios and the synthetic amounts. [Paired evidence](../rsi/evidence/paired-net-value-scenarios.json)

The shared input validator also used to round during its range check. It now preserves inputs at the signed limits and rejects values just outside them, including inputs with excessive exponents. All 15 controls agreed across three Decimal contexts. [Decimal input evidence](../rsi/evidence/decimal-input-bounds.json)

The planner now keeps fractional time and token budgets exact and compares estimated value per unit of time as a rational number. It stopped selecting over-budget combinations in the restricted-context controls and selected the denser of two almost tied options. Equal priorities and paid deferrals kept their prior order. The median of nine ordinary in-process calls rose from 21.9 to 25.5 microseconds in the recorded run. [Planning evidence](../rsi/evidence/exact-planning-order.json)

## Reconcile Ambleout's archived route measurements

The three documented listing routes explained 563,882 of 586,959 observed runs and 18.307 GB of 19.558 GB in their historical window. That left 23,077 invocations and 1.251 GB outside the listed routes. The six replays covered smaller ranked lists, missing totals, overlapping counters and mismatched windows. This adds an independently reproducible arithmetic check to the existing case study. [Evidence](../rsi/evidence/ambleout-archived-routes.json) · [Case study](ambleout.md#evidence-from-production)

Origin invocations plus simulated cache hits account for every archived response in each Ambleout workload. The source replay drops HTTP errors other than 404 before counting either category. A synthetic candidate that dropped 61 responses had passed the numeric cost gate before the response-accounting check. The new gate rejects it and preserves all four archived outcomes. Nine controls took 2 ms. The archive still lacks per-request identity and status. [Coverage evidence](../rsi/evidence/ambleout-classified-replay-coverage.json)

The case study now describes equal request counts and complete response accounting. Local HTTP checks verified the `/frugal/` page, script, and benchmark data. Scripted checks covered the human and unmatched crawler summaries. The AgentLane bridge was unavailable for visual review.

An opt-in workload fingerprint checks whether the supplied replay inputs agree before comparing measured growth. Equal request and category counts previously let both a reordered stream and a changed filter pass. The fingerprint blocks these cases and a numeric exception for mismatched inputs. Absolute limits still evaluate and the old policy output remains unchanged when the gate is disabled. All 20 synthetic controls took 1 ms. The archived Ambleout replays lack input fingerprints. [Evidence](../rsi/evidence/measured-workload-fingerprint-gate.json) · [Policy](../references/policy.md)

The offline reconciliation and PostgreSQL evidence commands now carry a reviewed input digest into measuring mode. Both commands previously dropped the field. All 12 CLI controls passed in 1.45 s on the local machine. Plain summaries and older snapshots were unchanged, and private source fields stayed out of exports. [CLI evidence](../rsi/evidence/replay-fingerprint-export-continuity.json)

## Enforce exact policy boundaries

Six synthetic per-operation, growth, reserve or exception decisions previously rounded past an exact boundary. The gate now rejects them while preserving display values. Ordinary limits, missing evidence, zero inputs and valid exceptions matched the earlier outputs. [Evidence](../rsi/evidence/exact-policy-boundary.json)

Five earlier decisions moved out of active state after all 62 records passed. The retained 57 passed after archival. Recover the earlier entries with `git show 7acfd83:rsi/state.json`.

## Share a static scan across several routes

The 16-route fixture went from 304 source-read calls to 19 and from 16 edge walks to one. All successful per-route reports matched the separate commands, including schedule details and traversal limits. For the nine reviewed Ambleout routes across two local archives, separate scans made 4,917 read calls. One scan per revision made 1,087 and returned the same traces. These are local source analysis counts. [Frozen trace evidence](../rsi/evidence/shared-static-route-traces.json) · [Ambleout source replay](ambleout.md#local-replay)

Larger inventories also share provider and finding lookups. Path field reads fell from 96,403 to 6,173 in the sparse fixture and from 240,308 to 13,214 in the dense fixture. All seven outputs matched, including ranked findings and omission counts. An unconditional index added about 36–57 microseconds in the archived Ambleout graphs. Both now use direct filtering because their inventories have fewer than 64 evidence rows. Paired local timings there were mixed in the accepted version. [Evidence](../rsi/evidence/trace-evidence-sharing.json)

Five earlier decisions moved out of active state after all 61 passed deep verification. The 56 retained decisions passed again. Recover the original entries with `git show 3b4b001:rsi/state.json`.

## Separate gross resource use from traffic-adjusted use

One route's observed transfer rose from 400 to 700 bytes as project traffic doubled. Its adjusted transfer fell from 400 to 350 bytes per 1,000 project requests. The overall project rate was unchanged. Thirteen controls preserved the gross reports, carried through omitted-route uncertainty, and withheld rate verdicts for missing, zero or mismatched request counts. This is a synthetic comparison. The Ambleout archive still lacks a matched second production window. [Evidence](../rsi/evidence/traffic-adjusted-attribution.json) · [Input format](../references/providers.md#check-how-much-ranked-routes-explain)

## Account for changes in what people request

In a local fixture, simple and filtered requests each saved one byte, while average usage rose by 3,800 bytes per 1,000 requests. A larger share of expensive filtered requests added 4,800 bytes, and the improvements within each class removed 1,000. Fifteen frozen controls covered pure shifts, interacting shifts, fractional rates, new traffic and incomplete evidence. In a second local check, 120 seeded cases matched an independent calculation using before and after weights. The archive has no complete paired production breakdown for Ambleout. [Evidence](../rsi/evidence/traffic-mix-decomposition.json) · [Workflow](../references/model.md#explain-a-measured-change-in-resource-use-per-request) · [Original decomposition](https://doi.org/10.1080/01621459.1955.10501299)

## Test joint usage assumptions and price thresholds

Two simultaneous increases added four dollars beyond their separate effects in both the synthetic allowance and tier cases. Their resource effects were additive. The product and negative controls changed resource use and price in opposite directions. Across sixteen cases, ordinary reports stayed the same, and the eight unbilled pairs still used one price calculation. Missing, partial and stale evidence stayed unknown where required. [Evidence](../rsi/evidence/paired-sensitivity-interactions.json) · [Input format](../references/model.md#test-two-assumptions-together)

When several pairs touch the expected workload, Frugal reuses evaluations of the exact same assumption point. The eight-pair fixture used 18 equation evaluations instead of 51 and 18 quotes instead of 34. All ten reports matched byte for byte. An alternating 21-run comparison took 397 versus 585 microseconds for that fixture. The unknown-meter workload was slightly slower despite requiring fewer equations, and workloads without pairs did the same amount of work. [Evidence](../rsi/evidence/reuse-paired-evaluation-points.json)

Four older decisions and four lessons moved out of active memory. Both saved files remain recoverable at `15a9402`. All 60 active decisions passed before archival and the retained 56 passed after it.

## Resume from the local checkpoint

Five previously verified decisions are recoverable with `git show 3be6495:rsi/state.json`. The retained 57 decisions passed a deep audit after archival. Consult the current queue in [RSI state](../rsi/state.json).

A later five-decision archive is recoverable with `git show 79aed92:rsi/state.json`. The retained 56 decisions passed a deep audit after that archive.

Five more decisions and four overlapping lessons are recoverable at `2a2082e`. The retained 56 decisions passed after archival.

## Reconcile ordinary input, cache reads and cache writes

Two reviewed input conventions produced the same synthetic $40 quote for the same work. The importer excludes reasoning subcounts and aggregate writes when their billed components are present. It can infer a uniquely missing write bucket and leaves prices unknown when the required counts cannot be resolved. Fifteen local controls passed. A measured token gate also ran end to end with the imported output. [Accounting evidence](../rsi/evidence/reconcile-ai-token-meters.json) · [Workflow](../references/providers.md#review-text-inference-token-usage)

### Rejected uniform savings from shortening a prompt

Shortening a 1,024-token prefix to 900 tokens saved $25.44 in the synthetic fragmented workload and added $29.04 in the warm workload. The workload and output assumptions stayed the same. The shorter prefix no longer qualified for the modeled cache in either case. Missing usage and expired prices yielded unknown bills, and changed request counts were refused. No model requests were made. [Matched pricing evidence](../rsi/evidence/prompt-shortening-under-cache-threshold.json)

A direct Messages import produced byte-identical results to manual normalization for all eight valid cases. In the documented usage example, 2,048 uncached tokens, 1,800 cache reads and 248 cache writes gave 4,096 total input tokens. The importer preserves separate write lifetimes. A zero total resolved both lifetime meters to zero, and a positive total without a breakdown left both unknown. Seven invalid cases failed without disclosing private content. The CLI suite took 1.1 seconds locally. [Direct usage evidence](../rsi/evidence/direct-messages-cache-meter-import.json) · [Messages cache counts](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)

A Responses import matched nine manually reconciled cases and rejected seven invalid records. The example's 7,000 input tokens split into 2,000 ordinary tokens, 2,000 reads and 3,000 writes across two lifetimes. Its 400 output tokens already included 80 reasoning tokens. Missing write details in an older record remained unknown. The local CLI suite took 1.2 seconds. [Inclusive response evidence](../rsi/evidence/direct-responses-cache-meter-import.json) · [Responses usage schema](https://developers.openai.com/api/reference/typescript/resources/responses/methods/create)

Opt-in token bounds matched 100 exhaustive assignments across four disjoint counters. Nine named controls kept ordinary output byte-identical and covered a known write aggregate with an unknown lifetime split. A 0–60 range passed a measured usage cap of 60 and left 59 undecided. The local suite took 3 ms. [Token bounds evidence](../rsi/evidence/partial-token-quota-bounds.json) · [Importer workflow](../references/providers.md#review-text-inference-token-usage)

One exact combined Responses count recovered a missing input or output subtotal in all 75 seeded cases. Ten named controls rejected contradictions, retained missing counts when the combined total was unavailable, and preserved ordinary output. The local suite took 3 ms. [Subtotal evidence](../rsi/evidence/combined-response-token-residual.json)

### Rejected a blanket SDK retry reduction

With three application attempts, the installed OpenAI Python SDK made nine transport attempts in the sustained failure replay. Turning off its retries cut this to three and lost two successful recoveries. An unrelated flaw persisted in both configurations. The outer loop issued three calls after a provider stop directive. The in-process transport produced synthetic responses and counted actual attempts by the SDK. It skipped waits and made no external requests, so it establishes neither service latency nor billed token counts. The optional suite used OpenAI Python 3.61.0 and HTTPX2 2.17.0 and took 2.03 s. [Rejected retry comparison](../rsi/evidence/nested-model-retry-clamp.json) · [SDK retry handling](https://github.com/openai/openai-python#retries) · [Retry placement](https://aws.amazon.com/builders-library/timeouts-retries-and-backoff-with-jitter/)

The Python scan now flags seven confirmed shapes of layered retries in its fixtures. It reported zero findings for 25 negative controls, including disabled SDK retries, shadowed names, single attempts, and ordinary batch loops. The 32 source reads were unchanged, and private argument text stayed out of the report. The local suite took 11 ms. This signal identifies a possible attempt multiplier. The billing effect depends on actual failures and provider usage. [Static evidence](../rsi/evidence/python-nested-model-retry-signal.json)

An outer-loop prototype reduced the provider-stop and long-delay scenarios from three transport attempts to one. It honored a valid delay that fit the caller's remaining time and withheld a retry whose requested wait would exceed that time. Moving all nine possible attempts into the SDK kept a recovery but stretched it from 3 to 15.5 virtual seconds. The outer guard still allowed a single SDK call to wait 10 seconds. Eleven controls took 571 ms of local time. The transport and clock were simulated, with no live calls or token charges. [Timing evidence](../rsi/evidence/model-retry-outer-provider-signals.json)

A separate async prototype stopped before the transport when a logical operation exhausted its local attempt budget. A sustained failure reached the mock four times under its cap, down from nine. A six-attempt budget preserved a recovery that occurred on the sixth request and withheld one that needed a seventh. Two concurrent tasks used a shared cap of three, and independent tasks used distinct caps. Ten controls took 3.14 s in the recorded run. This counts requests through one SDK in a single event loop. [Attempt boundary evidence](../rsi/evidence/async-model-transport-attempt-boundary.json)

Resetting the owner's context alone let a detached child use the inherited allowance after exit or cancellation. Closing the shared allowance reduced new attempts from one to zero in both cases. A previously started request still counted once, and its subsequent retry was refused. A separate operation with a fresh allowance completed normally. Five controls took 3.44 s locally. The original attempt boundary suite still passed. [Scope exit evidence](../rsi/evidence/close-inherited-model-attempt-scope.json)

A cooperative operation deadline stopped a pending SDK retry, reducing the local mock trace from two physical attempts to one. Ordinary success, manual cancellation and a fresh follow-up retained their outcomes. A custom transport that swallowed cancellation still made another attempt, even though the caller ultimately saw a timeout. Seven controls took 3.57 s. These are scheduled local boundaries, with no measurements of remote cancellation or fees. [Operation deadline evidence](../rsi/evidence/async-model-operation-deadline.json)

Reading the current deadline in the request hook blocked the extra attempt after cancellation was suppressed. It also refused requests with deadlines already past before the timeout callback could run. Extending the deadline still permitted a request, and the eight unaffected controls matched. Eleven local controls took 452 ms. This covers the tested request hook and event loop. [Transport deadline evidence](../rsi/evidence/monotonic-model-transport-deadline.json)

## Move response verification before expensive work

In a 30-request local HTTP replay, conditional responses reduced body transfer from 73,530 to 2,451 bytes. Rendering before checking a digest still rendered 30 times. Preparing two language digests at publication reduced that warm workload to one serving render and two publication renders. The cold workload increased from 20 total renders to 60, and the workload with a change before every request increased from 15 to 45 without reducing transfer. Seven matched controls preserved the visible content, access denial, and response variants. The local suite took 279 ms. Counts exclude HTTP headers, transport, and hosting charges. The prerecording runner avoided the standard library’s automatic zero content length on an empty 304 response. [HTTP experiment](../rsi/evidence/conditional-payload-work-transfer.json) · [Conditional GET](https://www.rfc-editor.org/rfc/rfc9110.html#section-13.1.2)

Keeping a versioned digest after its first render reduced the same warm trace to one render with zero publication renders and 30 local metadata lookups. A two-entry cache reduced seven renders to four when one key was reused frequently. With three keys accessed in a cycle, it saved no renders and incurred 12 inserts and ten evictions. Eight matched controls preserved response bytes, visible content, and denial behavior. The local suite took 437 ms. The prototype requires complete authoritative version information and falls back to rendering when that information is unavailable. [Bounded digest evidence](../rsi/evidence/bounded-first-read-http-validator.json)

The offline replay matched three local HTTP cases and 120 seeded comparisons with an independent list model. In one fixture, both total transfers were unknown, while the avoided body was known to be 100 bytes because both strategies sent the same unknown-sized body. The local suite took 53 ms including a 20,000-request, 16-capacity replay. [Replay evidence](../rsi/evidence/offline-http-validator-replay.json) · [Trace workflow](../references/model.md#count-the-work-behind-an-unchanged-response)

With one hot representation and 64 worker lifetimes, projected renders rose from one to 64 while transferred bytes remained identical. When worker isolation protected a hot key from other traffic, renders fell from 12 to nine at equal total capacity. The model matched 120 independently partitioned traces, and the 20,000-request control included all 64 scopes. The local suite took 26 ms. These are modeled effects of supplied routing, with no assumption about a provider's actual routing or concurrency. [Worker evidence](../rsi/evidence/worker-local-http-validator.json)

### Rejected prediction from the start of a response

Compressing a 512-byte prefix before deciding whether to compress the full body cut calibration compressor input from 403,219 to 138,072 bytes and retained 97.6% of calibration transfer savings. It lost all the savings when compressible content appeared later. The tail-heavy body went from 1,610 to 76,024 encoded bytes and the middle-heavy body from 5,619 to 57,620. All contents round-tripped and encoding eligibility stayed intact. Eight synthetic cases ran in 67 ms using Python 3.13.0 and zlib 1.2.12. The prefix rule remains a rejected benchmark prototype. [Compression evidence](../rsi/evidence/prefix-only-compression-transfer.json) · [HTTP encoding selection](https://www.rfc-editor.org/rfc/rfc9110.html#section-12.5.3)

The follow-up retained the exact compression result for each version after its first use. A warm case fell from 20 to one compression while sending the same 94,460 bytes. An incompressible body fell from 12 attempts to one and needed only one metadata entry. Transfer and decoded content matched across ten controls. The byte-churn, oversized and missing-version cases avoided zero calls. The 93 ms local suite counts encoded memory separately from the overhead of metadata and transient buffers. [Versioned encoding evidence](../rsi/evidence/versioned-compression-verdict-reuse.json)

## Measure repeated work in row-access policies

A row-independent access helper fell from 20,001 tracked calls to one on 20,000 rows in local PostgreSQL. The same prepared read produced distinct correct row sets with two identities, using two helper calls in total. A guest role remained denied after switching roles. The correlated helper still ran 20,000 times, and its correlated plan took 6.77 ms versus 5.87 ms in the recorded run. The ten-control suite took 1.47 seconds. These are fixture measurements under restricted database roles, with no live policy changes. [Matched policy evidence](../rsi/evidence/rls-statement-invariant-helper-work.json) · [Supabase policy guidance](https://supabase.com/docs/guides/database/postgres/row-level-security#call-functions-with-select)

Executed-plan imports now accept reviewed transaction function counts for measured policies. The 20,001-to-one comparison passed, while the reverse comparison violated the cap. A smaller count with a different result fingerprint stayed rejected. Sixteen cases kept missing counts unknown, preserved a measured zero and validated the existing plan counters and output shape. The recorded local suite took 1.32 seconds. [Measured policy evidence](../rsi/evidence/postgres-transaction-helper-evidence.json) · [Importer workflow](../references/providers.md#postgresql-query-plan-evidence)

### Rejected addition of inclusive helper times

Summing a parent and child helper's inclusive times counted overlapping work. The nested fixture reported 47.31 ms when summed inclusively and 23.74 ms when summed as tracked self time. Independent top-level calls matched at 11.90 ms. A report with the child deliberately omitted showed just 0.14 ms of parent self time, so selective coverage matters. Disabled tracking stayed unknown. Five local controls matched the query results with an independent arithmetic model, taking 1.07 seconds. [Nested timing evidence](../rsi/evidence/postgres-inclusive-function-time-additivity.json) · [Timing definitions](https://www.postgresql.org/docs/14/monitoring-stats.html#MONITORING-PG-STAT-USER-FUNCTIONS-VIEW)

An executed plan can now carry per-helper self time into measured policies. Inclusive time stays in the observability summary. Fourteen controls covered nested live timings, actual zero, unknown observations, contradictory timing, and distinct namespaces for time and counts. The suite took 1.63 seconds locally. [Timing meter evidence](../rsi/evidence/postgres-self-time-meter-evidence.json)

## Review reads and writes on D1

The D1 statement importer keeps rows read and written separate. In a matched synthetic replay, the read rule passed with 4,990 fewer rows, and the write rule rejected five additional writes. Reviewed outputs matched. Fifteen controls covered incomplete scopes, unavailable metadata, failures, zero and redaction. The paired run took 35 ms including the importer CLI. These are fixture values. [Measured policy evidence](../rsi/evidence/d1-query-row-evidence.json) · [D1 result fields](https://developers.cloudflare.com/d1/worker-api/return-object/)

Nine inventory pricing controls retained the existing rate profiles and reproduced the published $2 overage for 100,020 full-month databases. A 7.5 GB-month example added $1.875 for storage. Combining both with $7.501 in Workers and row charges yielded an $11.376 modeled subtotal with one subscription fee. An unavailable database count kept the total unknown. The paired calculation took 1 ms locally. [Tariff evidence](../rsi/evidence/d1-storage-database-tariff.json) · [Runnable example](../references/providers-cloudflare.md#price-monthly-d1-inventory)

Wrangler discovery found D1 in seven local fixtures and left six controls without a D1 finding. Both arms used 24 file reads and 24 calls to inspect Wrangler declarations across full and brief scans. The 67-environment fixture returned 64 details plus three omissions, and identifier values stayed out of the reports. A D1 declaration selects relevant lessons without requiring a billing report. The paired run took 19 ms. [Discovery evidence](../rsi/evidence/wrangler-d1-binding-evidence.json) · [Provider workflow](../references/providers-cloudflare.md#find-declared-d1-bindings)

### Compare partial and full indexes

Three local D1 replays varied the active share from 5% to 95%. Ordered outputs and the final 6,160-row state matched across all three index designs in each replay. At 5% active, the full and partial indexes both cut active-listing reads from 18,000 to 56. The partial index halved archive-insert writes from 192 to 96 relative to the full index. It also used 135,168 database bytes after migration versus 253,952 with the full index. Archive-listing reads rose from 90 to 1,633 compared with the full index. Writing new active rows still cost 128 row writes in both indexed designs, compared with 64 without an index. [Local D1 results](../rsi/evidence/d1-partial-index-tradeoff.json) · [SQLite partial indexes](https://www.sqlite.org/partialindex.html)

This supports measuring hot and historical queries separately before choosing an index. Include state transitions, migration writes and storage. The recorded simulator run took 1.925 seconds. The optional dependencies occupied about 162 MiB on the development Mac. Direct binding access stalled in the initial smoke test, so the harness runs one fixed workload through the local Worker and disables the simulator's default metadata fetch. The run measures local D1 counters and leaves production billed units, latency and savings unverified. [Simulator documentation](https://developers.cloudflare.com/workers/testing/miniflare/) · [Fixture](../benchmarks/d1_local/fixture.mjs)

To reproduce with Node 22 or newer, install the locked optional dependencies in a temporary directory. Package installation fetches public dependencies unless they're already available in the npm cache. The comparison runs locally with one loopback listener and no provider credentials.

```sh
d1_lab=$(mktemp -d)
cp benchmarks/d1_local/package.json benchmarks/d1_local/package-lock.json "$d1_lab/"
(cd -P "$d1_lab" && npm ci --ignore-scripts --no-audit --no-fund)
FRUGAL_D1_NODE_ROOT="$d1_lab" python3 benchmarks/rsi_d1_partial_index.py --anchor 0a3ae35 --baseline fbdf256
```

### Sweep demand and account allowances

An opt-in sweep now raises the same demand variable in both workloads. With the illustrative D1 allowances consumed, the partial index was cheaper at 600,000 archived listing batches per month and more expensive at 650,000. With room in the read allowance it was cheaper at all four samples. With room in the write and storage allowances it tied at zero batches and cost more at later samples. The 12 controls took 52 ms including the CLI, rejected mismatched demand, and retained unknown results for stale rates and missing usage. These are projected directions based on the local replay. [Frozen comparison](../rsi/evidence/matched-demand-cost-sweep.json) · [Runnable workload](../references/model.md#sweep-a-candidate-assumption)

Reusing the first shared sample as the expected case reduced pricing calls from six to four for two points, and from 42 to 40 for 20 points. All eight reports matched, including stale prices, an unknown meter, a conditional delta and a rejected mismatch. The paired controls took 9 ms. [Pricing call evidence](../rsi/evidence/reuse-first-matched-sweep-sample.json)

### Resolve whole-demand price ranges

A prototype for one linearly changing meter per alternative found a cheaper middle range that both endpoint samples missed. It matched 120 exhaustive rational references with 1,774 bill-difference evaluations in place of 4,933. It used four evaluations to model the hypothetical D1 range from zero through one trillion archive batches. Under those assumptions partial indexing was cheaper through 622,222 batches and full indexing was cheaper from 622,223. Missing tiers remained unknown beyond their coverage. The experiment took 143 ms including the exhaustive oracle. The prototype requires continuous prices and reviewed fixed costs and remaining credit. Rounded billing units remain unresolved. [Frozen crossover evidence](../rsi/evidence/affine-bill-crossover.json)

The local command now derives fixed charges and remaining credit from reviewed account usage and dated profiles. Thirteen controls covered stale prices, absent fixed usage, reused credits, rounded fixed quantities and a finite tariff. The D1 example kept its four evaluations and exact transition. The paired run took 33 ms including the CLI. The validated scope covers one changing meter per alternative. [Priced range evidence](../rsi/evidence/priced-meter-demand-ranges.json) · [Runnable example](../references/model.md#compare-an-exact-demand-range)

An exact sweep can now read the ordinary workload equations and shared-usage file directly. Four equivalent model forms matched the separately specified meter comparison, including a split read term and an exactly representable division. Nonlinear expressions, more than one changing meter, an unknown common reading and mismatched demand stopped the exact calculation. Sixteen controls took 44 ms including the CLI. [Workload extraction evidence](../rsi/evidence/derive-exact-affine-workload-axis.json)

A follow-up prototype lets multiple quantities vary with demand. It applies each account credit across all eligible meters and locates where the combined charges exhaust it. Eighty exhaustive references matched with 18,532 of 93,009 meter evaluations. In a hypothetical D1 workload with two archived inserts per listing batch, the partial index was cheaper through 57 batches and from 406,965 onward. The full index was cheaper between those points. The run took 726 ms including the exhaustive oracle. These ranges depend on the assumed growth, prices and shared usage. [Joint curve evidence](../rsi/evidence/joint-affine-account-curves.json)

The opt-in joint workload sweep kept both transitions with 11 bill differences and 44 varying-meter evaluations. The ten controls also covered an already used credit, rounded variable pricing, stale profiles and mismatched demand. The paired run took 77 ms including the CLI. The single-meter path retained its results. [Joint workflow evidence](../rsi/evidence/price-joint-workload-axis.json)

Joint exact mode now accepts a fixed-cost alternative at the same demand. In the synthetic comparison a $5 fixed fee tied with $1 per session at five sessions and became cheaper from six. Comparing two fixed-cost plans across one trillion possible sessions used zero varying-meter evaluations. The nine controls took 49 ms and kept stale prices and missing charges unresolved. [Fixed-cost evidence](../rsi/evidence/constant-cost-workload-axis.json)

### Bound price directions across billing blocks

A separate prototype bounds the extra charge from rounding, then checks small unresolved ranges at exact points. Across 80 seeded workloads it established 5,942 of 6,042 directions with no disagreement against the exhaustive oracle. A trillion-position fixture needed ten analytic and five exact comparisons. A different fixture with alternating prices remained unresolved under its point budget, and a meter whose rounded usage could exceed its published tiers stayed unknown. The paired run took 154 ms including the oracle. This remains a one-meter experiment. [Rounded comparison evidence](../rsi/evidence/rounded-demand-crossover-bounds.json)

Refining at billing block boundaries recovered 1,222,223 unresolved demand points in an illustrative R2 comparison by checking four stretches. The fixture used the published Class A Standard tariff and an assumed $1 extra fixed cost for the alternative using fewer operations. It favored that alternative from 500,001 demand units under the stated assumptions. Across 80 seeded fixtures the new refinement established 6,152 of 6,182 directions, up from 6,066 with point refinement. Every asserted direction matched the oracle. Dense alternating prices still exceeded the budget. The paired run took 200 ms. [Boundary evidence](../rsi/evidence/rounded-crossover-boundary-refinement.json) · [R2 pricing](https://developers.cloudflare.com/r2/pricing/#r2-pricing)

Both local pricing commands now expose opt-in block refinement for one changing meter per workload. The R2 comparison used four stretches and 17 price differences with refinement. With zero stretches, 1,222,223 demand values stayed unresolved. Ten controls included stale rates, missing fixed usage and the unchanged default. The paired run took 126 ms including both CLI paths. [Workflow evidence](../rsi/evidence/price-rounded-workload-axis.json) · [Runnable example](../references/model.md#compare-rounded-billing-units)

Sharing the continuous tariff calculations across the two rounding bounds reduced curve preparations from 932 to 618 and charge evaluations from 5,082 to 3,244 across 80 seeded cases. Every report matched, including the published R2 fixture, a capped tariff and a range whose prices alternated. The paired run took 45 ms. [Pricing reuse evidence](../rsi/evidence/reuse-rounded-pricing-curves.json)

## Price discrete monthly billing units

A priced meter can now round its monthly post-allowance quantity once before marginal pricing. In the million-operation fixture, one physical operation above the allowance occupied one billing block. The quote kept the observed overage of one beside the billable quantity of one million. Fifteen named cases and 120 rational comparisons covered exact boundaries, tiers, credits and unavailable prices. Exact decimals down to 30 places and legacy quote output matched. The local suite took 6 ms. [Rounding evidence](../rsi/evidence/rounded-monthly-billable-quantities.json) · [R2 billing units](https://developers.cloudflare.com/r2/pricing/)

A marginal price calculation now evaluates both ends of an added quantity at the intervening tier boundaries. The endpoint-only method missed a minimum or maximum in 37 of 90 generated cases, including a $15 upper bound where both endpoints gave $3. The new calculation matched all 90 independent enumerations. Nineteen controls took 31 ms. An exact R2 Class A count at the allowance priced the next operation at $4.50. Uncertain locations within a billing block remained unknown in this iteration. [Marginal evidence](../rsi/evidence/continuous-marginal-meter-bounds.json)

The next comparison added rounded billing position ranges. One R2 Class A operation could add $0 to $4.50 when existing usage ranged from 1,000,000 to 1,000,001. The algorithm examines threshold-adjacent blocks without visiting each block. The widest artificial case spans 10^60 blocks. All 100 enumerated controls matched, and uncovered rates stayed unknown. Twenty controls took 167 ms including the oracle. The previous continuous suite's round-unknown result can be reproduced from its recorded candidate revision. [Block position evidence](../rsi/evidence/rounded-marginal-meter-bounds.json)

Including current eligible charges and optional bounds for other meters narrowed 48 of 90 modeled marginal net ranges. All 90 gross and net results matched rational enumeration, including rounded tariffs. A $2 increase beyond a depleted credit became exactly $2, and a different $2 increase became zero with enough credit remaining. Eleven controls took 144 ms. The model adds usage to one meter and holds other charges fixed within each comparison. [Credit evidence](../rsi/evidence/position-aware-marginal-credit-bounds.json)

Quoting two $8 changes separately reused the same $10 credit and predicted zero additional cost. A joint accounting run gave $6. The experimental range calculation covered all 100 independent generated cases and reached the exact upper result in 92. Adding individual net estimates underestimated the upper cost in 16. In one correlated case, independent inputs produced $0–$8 around an exact $1 result, so preserve joint scenarios when available. Ten controls took 4 ms. [Joint credit evidence](../rsi/evidence/joint-increment-shared-credit.json)

A bounded search tightened the $10 conservative upper bound to an attainable $3 in a finite independent case. Across 120 generated cases it matched enumeration and processed 42 frontier pairs, compared with 3,016 possible complete combinations. It needed no pair search in 111 cases where a feasible choice reached the upper bound already. A deliberately large frontier hit the work cutoff and retained an upper bound of 3,190 against the enumerated maximum of 1,595. Eleven controls took 31 ms. This is a local prototype for finite independent usage states. [Bounded frontier evidence](../rsi/evidence/bounded-joint-credit-frontier.json)

Refinement ran only when the first bounds straddled a budget limit. It resolved 20 of 24 open decisions and left four unknown. It used zero extra search in the other 56 cases. Under the same large fixture, an extra budget of 512 pair expansions and score evaluations narrowed the possible maximum from 0–3,190 to 1,591–1,599 in 510 counted operations. The decision stayed unknown at a limit of 1,595. Eight controls took 160 ms, including exhaustive reference calculations. [Conditional refinement evidence](../rsi/evidence/decision-led-joint-credit-refinement.json)

Pricing rounded forecasts after display rounding hid a billed block and delayed one budget crossing by a day. Keeping exact observed amounts and rational rates through projection restored all 90 seeded reference results, up from 35. It also handled events and reporting-gap headroom. The dated R2 fixture priced an illustrative threshold crossing at $0.015 and detected the budget limit on day zero. Ten controls took 37 ms. Nineteen older unrounded outputs and quote counts matched the immediately preceding revision. [Forecast billing evidence](../rsi/evidence/rounded-forecast-billing-precision.json)

The dated R2 profile reproduced Cloudflare's $14.85 Standard, $29.90 Infrequent Access, and $104.40 asset-hosting estimates using the usage quantities in its tables. At the same operation count, a counterfactual using one million retrieved GB instead of the table's 1,000 GB came to $10,019.90. Twelve controls covered free allowances, shared buckets, rounding, missing quantities, stale prices, and the unchanged Workers quote. These are modeled examples, with the Infrequent Access minimum supplied as a reviewed storage quantity. [R2 profile evidence](../rsi/evidence/cloudflare-r2-rounded-catalog.json) · [Provider examples](https://developers.cloudflare.com/r2/pricing/#r2-billing-examples)

Two one-hour Standard storage traces had identical byte-seconds. One spanned a single billing day and the other spanned two. Their peak-based quantities were 15 and 30 GB-months, with dated modeled prices of $0.075 and $0.30. The time-average estimate had put both within the free allowance. Ninety independent hourly traces matched the interval sweep, and sampled coverage preserved missing days and an unknown total. Thirteen controls took 18 ms. [Daily peak evidence](../rsi/evidence/r2-storage-daily-peak-accounting.json)

Two fixtures held 100 GB every day. Keeping the same object gave 100 GB-months of Infrequent Access lifetime commitment. Replacing it daily gave 3,000 GB-months, or $30 at the dated storage tariff versus $1 for the long-lived object. These commitments can span billing cycles. The five-day example reproduced the provider's 1,000 GB-month minimum for 1,000 1-GB objects. The tool matched 80 independent checks and left lifetime totals open for active cohorts. Twelve controls took 19 ms. [Lifetime evidence](../rsi/evidence/r2-infrequent-object-residency.json)

At matched demand, switching a 1,000 GB cohort from Standard to Infrequent Access cost $4.15 more when it required a new Class A write block and $4.85 less when it fit an already billed block. Using the storage rate alone predicted savings in 67 of 90 seeded cases where the combined comparison showed a tie or a higher bill. Account-wide comparison matched all 90 cases in 349 ms. It withheld a verdict when a required quantity was unknown or a price was stale. The modeled month uses stable class placement and reviewed quantities. A migration needs separate estimates for copy operations and any remaining storage commitments. [Storage class comparison](../rsi/evidence/r2-class-switch-shared-usage.json)

An opt-in comparison bounded architecture differences in 100 synthetic cases with unknown total bills. It determined a strict direction or exact tie in 92 cases. In one control the same missing charge could saturate the available credit, widening the result to a possible $3 decrease or $3 increase. The 100 cases and 18 named controls took 41 ms locally. The R2 CLI also preserved a modeled $4.85 saving with an unknown unchanged Class B charge and withheld the result with an unknown Class A quantity changed by the workload. [Conditional comparison evidence](../rsi/evidence/conditional-shared-usage-delta.json)

The next comparison covered changed quantities when the common billing position was unknown. It matched all 90 independent tariff enumerations, left full totals unknown, and resolved a direction or tie in 62 cases. For the same R2 Class A example, the CLI now shows a possible $4.85 saving or $4.15 increase. This remains an undecided choice because the workload can fit an already paid block or start a new one. The 90 cases and 15 controls took 74 ms locally. Rates with an unpriced tail and changes to quantities eligible for an active credit remain unresolved. [Change across billing positions](../rsi/evidence/unknown-shared-meter-position.json)

A follow-up trial supplied reviewed ranges for the common quantity. It matched all 100 enumerated outcomes and narrowed 76 ranges. Only eight changed the decision, below the frozen minimum of ten. The 100 cases and 17 controls took 109 ms. The candidate was reverted. The next experiment asks whether the workload fits the current billing block, which could be cheaper to answer than collecting an account-wide quantity. [Rejected range trial](../rsi/evidence/reviewed-shared-meter-ranges.json) · [Value of information research](https://doi.org/10.1287/deca.2024.0187)

A follow-up prototype tested that smaller question across 100 synthetic comparisons and 5,332 billing positions. One yes-or-no answer resolved all 48 cases where the modeled worst-case regret avoided exceeded evidence cost. It asked nothing in 52 cases. In the pinned R2 example, fitting 1,000 additional writes into already paid capacity changes the modeled choice from a $4.15 increase to a $4.85 saving. $4.15 is the maximum regret this information could avoid under the modeled comparison. The suite took 43 ms. It covers a single flat rounded rate and uses no provider calls or measured acquisition costs. [Binary evidence trial](../rsi/evidence/decision-aware-billing-block-evidence.json) · [R2 billing units](https://developers.cloudflare.com/r2/pricing/#billable-unit-rounding)

Cloudflare's new Paid Observability tariff priced two fixtures with the same event count at $0 and $7 based on bytes and storage. It also found a storage charge under the ingestion allowance. The model reproduced the provider's $7 example, counted allowances once across datasets, and flagged stale pricing and unavailable byte readings in a 12-control suite that took 1 ms. This models the account's usage charges after the transition. Legacy Log Explorer and Enterprise renewal terms require separate pricing. [Tariff evidence](../rsi/evidence/cloudflare-observability-byte-pricing.json) · [Official tariff](https://developers.cloudflare.com/observability/pricing/)

The same 120 GB of accepted data contributed 28 GB-months of storage when received early and eight when received late. The late trace carried 20 GB-months into the next cycle with zero new ingestion. The replay matched 90 independent fixtures and handled exact expiry, preexisting storage and known partial coverage. The 15 controls and seeded trials took 16 ms. A separate synthetic replay of 20,000 cohorts took 46 ms locally. The results are projections from supplied timings and sizes. [Retention evidence](../rsi/evidence/observability-retention-peak-replay.json)

The scan now reports explicit Wrangler log and trace options separately for root and environment declarations. Fourteen cases covered JSON, JSONC, TOML, invalid rates, private destination names and a 64-row report cap. Existing reads and graph evidence matched the baseline after removing the new fields. The suite took 11 ms. Declarations provide a starting point for reviewing a deployment's settings and telemetry quantities. [Discovery evidence](../rsi/evidence/wrangler-observability-declaration-evidence.json)

A local logging prototype chose whether to build optional detail after each request finished. The mostly healthy fixture went from 19,437 to 5,353 uncompressed bytes and from 30 to five detail serializations. Gzip produced 504 and 283 bytes respectively. Mandatory diagnostics, audit records, selected samples and responses matched in all 90 generated workloads. Sampling entire requests before their outcomes lost required evidence in 79 workloads. The all-failure case produced identical bytes. The suite took 44 ms and made no provider calls. [Outcome-aware telemetry evidence](../rsi/evidence/outcome-aware-optional-telemetry.json) · [Sampling trade-offs](https://opentelemetry.io/docs/concepts/sampling/)

Naively deferring reads of mutable state changed the historical diagnostic values in 42 generated workloads. A bounded immutable snapshot preserved the expected events and order in all 100, and avoided some serialization in 43. With seven stages and capacity for three snapshots, a healthy request still emitted the four oldest records as the buffer filled. The suite took 8 ms. It assumes successful synchronous emission and measures the per-request buffer. [Snapshot evidence](../rsi/evidence/bounded-telemetry-snapshot-buffer.json)

A measured release policy combined request and diagnostic fingerprints with a log-byte cap and regression rule. It passed the optional-detail fixture and blocked whole-request sampling, missing audit evidence, altered demand, and a mismatched time window. A valid exception on a 470-byte increase still failed when diagnostics differed. A deliberately incorrect 345-byte compressed counter passed even though uncompressed output was 35,317 bytes. The policy depends on the measurement boundary being correct. Ten controls took 8 ms. [Policy evidence](../rsi/evidence/measured-telemetry-quality-policy.json) · [Runnable example](../examples/telemetry-policy.json)

A cumulative outcome prototype retained exact totals in all 80 generated traces, compared with 40 for individual records under matched intermediate delivery losses. It emitted 121,166 bytes versus 230,215. A single-event stream grew from 62 to 66 bytes. An unobserved close, missing generation or conflicting duplicate left the result partial. The 13 ms local comparison covers selected counters and preserves a separate role for detailed diagnostics. [Cumulative replay evidence](../rsi/evidence/cumulative-outcome-telemetry.json) · [OpenTelemetry counter semantics](https://opentelemetry.io/docs/specs/otel/metrics/data-model/#temporality)

The outcome importer now exports measured counts or limits for the existing policy gate. With one observed error and two unclassified outcomes, a cap of three passed, two remained unknown, and zero failed. Fifteen controls covered invalid data, exact zero, conflicts and missing snapshots. The 37 ms suite included a CLI call. The exporter keeps provider billing coverage partial. [Gate evidence](../rsi/evidence/cumulative-outcome-counter-import.json) · [Runnable example](../examples/outcome-counters.json)

An opt-in per-operation policy can divide a reviewed usage interval by an independently measured positive count. A one-third case exceeded a finite decimal limit even though its displayed lower endpoint equaled the limit. All 100 seeded decisions matched the rational reference. Nineteen named controls checked units, missing denominators, existing policies, reserves and exceptions. The paired CLI comparison took 50 ms. [Exact policy evidence](../rsi/evidence/bounded-measured-unit-policy.json)

The follow-up accepts positive denominator ranges. All 100 generated decisions matched exhaustive allocation, and 42 previously unknown cases became conclusive. A possible zero denominator stayed unknown. Reviewed correlation between otherwise independent ranges would still matter when the larger range crosses a limit. The suite took 6 ms. Use the earlier candidate `edf0286` to reproduce the original unsupported-denominator control. [Bounded ratio evidence](../rsi/evidence/bounded-positive-denominator-policy.json)

A separate prototype used a verified total over exclusive outcomes to refine both sides of a ratio. It matched 100 exhaustive controls and found seven new decisions. The frozen adoption threshold was ten, so the prototype was reverted. A possible zero denominator stayed unresolved. The reported result applies to the generated workload distribution. Reproduce the rejected candidate at `0a1c945`. [Rejected refinement evidence](../rsi/evidence/conserved-outcome-ratio-bounds.json)

The Cloudflare Queues tariff reproduced the published $35.60 and $239.60 operation examples. Separate controls established the shared operation allowance, the additional queue charge, and unknown totals when account queue counts are missing. The nine controls took 1 ms. Pricing uses provided operation counts and keeps compute and downstream charges separate. [Queues evidence](../rsi/evidence/cloudflare-queues-monthly-pricing.json) · [Official pricing](https://developers.cloudflare.com/queues/platform/pricing/)

Workers KV usage now has a separate paid profile. The fixture with 1,050 full-month namespaces reproduced the provider's $5 inventory charge. Adding the fixture's other KV operations and storage took KV to $39. The combined quote was $44.30, with one Workers subscription and request charges. Six named controls and 100 generated cases matched in 9 ms. A missing inventory left the total unknown and retained the known other charges. These are modeled amounts from reviewed quantities. Free daily limits, inventory proration and invoice rounding remain outside the replay. [KV evidence](../rsi/evidence/cloudflare-kv-monthly-tariff.json) · [Official pricing](https://developers.cloudflare.com/kv/platform/pricing/)

With a locked local Workers runtime, bulk reads took two binding calls for 105 distinct keys, down from 105 calls with the same 105 read units. Removing duplicate keys within reviewed scopes changed seven calls and seven reads to two calls and four reads. Under one synthetic account workload this changed modeled read charges from $3.25 to $1.75. Both cost zero under a spare allowance. The scoped candidate preserved order, permissions, missing values, metadata and separate revisions across all seven application controls. A direct raw response replacement failed because the local bulk result omitted `cacheStatus`. The benchmark preserves that counterexample and keeps scalar reads when the application uses the diagnostic. The paired replay took 3.71 seconds. Production latency and billing remain unmeasured. [Read shape evidence](../rsi/evidence/cloudflare-kv-read-shapes.json) · [Published pricing basis](https://developers.cloudflare.com/kv/platform/pricing/)

Reproduce with the locked `benchmarks/d1_local` dependencies installed in a disposable directory. Set `FRUGAL_D1_NODE_ROOT` to that directory and run `python3 benchmarks/rsi_cloudflare_kv_read_shapes.py --anchor 6b6cd87 --baseline 445a14e`.

The static scan now finds explicit KV bindings in Wrangler JSON, JSONC and TOML. Seven positive and seven negative controls kept the previous source-read counts and unrelated scan output. The reports distinguished root and named environment declarations, showed remote development flags and redacted identifiers. A 67-environment input retained 64 rows with a count for the three omitted. The suite took 50 ms. Bindings and possible meters identify what to investigate. Usage still requires reviewed account data. [Binding evidence](../rsi/evidence/wrangler-kv-binding-evidence.json) · [Wrangler scopes](https://developers.cloudflare.com/workers/wrangler/configuration/#environments)

Reading versioned summaries from KV listing metadata kept three pages and removed 11 value lookups. Serialized listing rows grew from 454 to 1,005 bytes while 3,301 value bytes were avoided. Mixed migration preserved all outputs and halved value lookups from six to three. A blind substitution under injected listing lag returned an old revision. The reviewed path kept the value read. The synthetic operation-only model charged $2.05 before and $7 with a backfill and one listing, tied at $20.50 with ten listings, and dropped from $6.15 to $4.50 for three listings with the backfill already finished. The 3.47-second local replay measures binding calls and logical serialized bytes. It leaves storage charges, network transfer and production consistency outside the result. Reproduce with the locked Miniflare dependencies and `python3 benchmarks/rsi_cloudflare_kv_list_metadata.py --anchor 8a6669f --baseline 4ec1a34`. [Listing replay](../rsi/evidence/cloudflare-kv-list-metadata.json) · [Provider guidance](https://developers.cloudflare.com/kv/api/list-keys/)

The daily quota check found a certain breach for 200,001 projected KV reads that occurred in two days. Against a 100,000 daily limit, the lowest possible peak was 100,001. Looking at all three days together would have missed the breach. It also detected an overlap where each cohort would fit by itself. All 120 exhaustive small controls matched, and nine invalid cases were rejected. The paired replay took 60 ms including the CLI. The example is projected and cannot establish actual rejected operations. The tight bounds use the time windows and treat operations as independently allocatable within them. [Quota evidence](../rsi/evidence/daily-quota-window-bounds.json) · [Example](../examples/cloudflare-kv-free-daily-quota.json) · [Preemptive scheduling background](https://doi.org/10.1002/nav.3800210113)

The check now quantifies the smallest number of operations that must move or be reduced. With ten operations on each of two separated days and a limit of five per day, the old single witness proved a shortfall of five. Two disjoint windows proved a total of ten. One witness understated the shortfall in 14 of 140 generated cases. All 140 exact counts and interval explanations matched, with existing peak bounds and statuses preserved. With partial coverage, ten remained a lower bound. The replay took 4 ms. [Shortfall evidence](../rsi/evidence/daily-quota-unavoidable-operations.json)

## Count catalog reads during static builds

A locked Next.js 16.4.6 static export requested a group list and three separate item lists. One complete catalog publication reduced four requests to one, from 71 to 193 response-body bytes, while preserving the six required pages and their visible route content. The per-group build failed for an empty child group. A complete publication still exported the six pages. A truncated publication built successfully with five pages, which the independent route list caught. The 12.91-second candidate replay uses a local catalog and fresh build directories. It does not measure production build time, publication cost, network compression or a hosting invoice. [Build evidence](../rsi/evidence/next-static-route-catalog.json) · [Framework static export documentation](https://nextjs.org/docs/app/building-your-application/deploying/static-exports)

The scanner now identified seven direct HTTP calls across six positive fixtures, with no findings on 18 controls including ordinary page fetches, shadowed bindings, and comments. Full and brief scans matched their source-read counts and preserved unrelated findings. The candidate replay took 32 ms. The detector covers straightforward literal HTTP arguments in direct statements. Indirect calls, runtime behavior and billing need separate measurement. [Scan evidence](../rsi/evidence/next-static-build-fetch-evidence.json)

In a loopback HTTP replay, four gzip responses used 146 body bytes. One flat publication with the same routes used 97 and one grouped publication used 81. With compression disabled, the original 71 bytes became 193 for the flat publication and 74 for grouped. With highly variable item IDs, the flat gzip publication was larger than the original, while grouped was smaller. A reader choosing one category got no body-byte improvement from the grouped full catalog. The eight scenarios took 47 ms. Counts exclude headers and TLS, and the replay leaves production billing and compression CPU unmeasured. [Transfer evidence](../rsi/evidence/build-publication-transfer-encoding.json)

An early route publication check matched every late verdict across 120 generated inventories. It skipped 111 modeled build starts on the fixture's deliberately mixed inputs, including same-size substitutions, missing required pages and unavailable generations. Seven invalid inputs were rejected and three CLI controls preserved exit behavior. The 105 ms replay verifies gate decisions and modeled starts. It does not estimate how often a production build receives an invalid catalog. [Publication gate evidence](../rsi/evidence/route-publication-quality-gate.json) · [Runnable example](../examples/route-publication.json)

The follow-up exercised the gate with real Next.js static exports. Four late checks ran four compilers, while the early version ran three. It rejected a truncated snapshot before compilation. When the upstream snapshot changed after review, staging the reviewed bytes produced both required pages. The late-only build used the changed snapshot and produced one page. A renderer that deliberately dropped a page still failed the post-build check after a valid preflight. The candidate replay took 21.75 seconds across four cases. These are local compiler launches and output checks. [Static build preflight evidence](../rsi/evidence/next-publication-preflight.json)

Replacing per-group conditional requests with one trusted digest manifest reduced a warm eight-group refresh from nine requests to one. Its response body grew from 168 to 704 bytes. Including HTTP/1.1 response headers and status lines, 1,689 bytes became 817. With one changed group the manifest took two requests and 1,463 response bytes, down from nine and 2,159. Cold or fully changed collections kept nine requests and sent 536 more bytes. The nine controls treated removals, corrupt cache entries, incomplete catalogs and scope mismatches consistently. The recorded replay took 37 ms. The first fixture sent `Content-Length: 0` on a 304 response. The corrected replay omits that header and replaces the original measurements in `55f9b05`. Request bytes, TLS, cache persistence and provider charges remain separate. [Corrected shard comparison](../rsi/evidence/shard-manifest-revalidation.json) · [HTTP Content-Length rules](https://www.rfc-editor.org/rfc/rfc9110.html#section-8.6) · [Content descriptor design](https://github.com/opencontainers/image-spec/blob/main/descriptor.md)

A matched Node.js replay found that the warm full manifest saved response bytes over HTTP/1.1 and sent more over HTTP/2. In the HTTP/2 fixture, nine conditional group requests used 696 bytes. One full manifest used 772 and one conditional manifest returning 304 used 64. With a changed group, the conditional manifest needed the full descriptor and two requests used 1,291 bytes versus 1,151 for nine. A corrupt cached manifest also fetched a full descriptor. All 12 cases kept the same catalog results. The 1.10-second candidate replay measured response bytes on reused loopback connections after a warmup request. TLS, request bytes and production performance remain open. [Transport evidence](../rsi/evidence/shard-manifest-http-transport.json) · [HTTP/2 header compression](https://www.rfc-editor.org/rfc/rfc7541.html)

The next prototype sent a merge patch for a changed manifest only when it matched the retained base and encoded smaller than a full descriptor. In one sparse fixture, the gzip body dropped from 659 to 252 bytes. The generated replay selected patches in 102 of 120 cases and reduced encoded bodies from 203,409 to 69,561 bytes across that workload. All 120 reconstructed manifests matched their required digests. A damaged base used a full descriptor. Damaged updates and incorrect pins blocked release, and the unauthorized scope received no descriptor body. The replay took 26 ms. These are serialized body sizes. Retention costs, server CPU and transport charges still need separate measurements. Reproduce with `python3 benchmarks/rsi_shard_manifest_delta.py --anchor 002a996 --baseline c0eedfc`. [Patch evidence](../rsi/evidence/shard-manifest-delta.json) · [JSON Merge Patch](https://www.rfc-editor.org/rfc/rfc7396)

To reproduce, install the optional, locked Next.js and React fixture dependencies in a disposable directory and run the benchmark from the repository. The framework packages are loaded only for this fixture. The lock also covers the framework's optional platform and image dependencies with their upstream licences. The replay makes catalog requests on loopback with framework telemetry disabled.

```sh
fixture_dir=$(mktemp -d)
cp benchmarks/next_build_local/package*.json "$fixture_dir/"
(cd -P "$fixture_dir" && npm ci --ignore-scripts --no-audit --no-fund)
FRUGAL_NEXT_BUILD_ROOT="$fixture_dir" python3 benchmarks/rsi_next_build_routes.py --anchor 2a6cc05 --baseline f9b1618
FRUGAL_NEXT_BUILD_ROOT="$fixture_dir" python3 benchmarks/rsi_next_publication_preflight.py --anchor 6eced26 --baseline 789688b
```

Two fixtures had the same message count and an average payload of 64 KB. The uniform fixture used six billed operations. The fixture with a message above the cutoff used nine. A ten-message batch with one retry per message and three empty pulls modeled 83 operations. The replay matched all 100 independently enumerated chunk and metadata cases. It left the upper total open for incomplete coverage and unknown empty pulls. The 16 controls and seeded cases took 29 ms. These figures use explicit operation and size assumptions. [Chunk evidence](../rsi/evidence/queue-per-message-chunk-accounting.json)

Acknowledging each message after its durable effect reduced a late failure from 20 to 12 billed reads and 40 to 32 total queue operations. Both arms still took two worker invocations. A fault after the effect committed produced the same final state using an idempotent store. All 100 seeded comparisons preserved completed effects, and 88 reduced billed reads. The six controls and seeded cases took 26 ms. This models one transient fault per batch with a local queue and store. [Acknowledgement evidence](../rsi/evidence/queue-durable-per-message-ack.json) · [Cloudflare acknowledgement behavior](https://developers.cloudflare.com/queues/configuration/batching-retries/#explicit-acknowledgement-and-retries)

The bounded polling prototype delivered all 52 burst messages in the modeled order. It made 20 empty reads with a 7-second p95 wait. A one-second fixed cadence made 89 empty reads with a 5-second p95 wait, and a five-second cadence made nine empty reads with a 29-second p95 wait. Backoff used one more empty read than the slow baseline while idle. All 100 seeded cases matched the independent clock replay, and 92 had a higher p95 wait than fast fixed polling. The suite took 7 ms, including the reference replay. The model assumes one consumer with immediate service and does not measure provider latency or charges. [Polling evidence](../rsi/evidence/bounded-empty-queue-polling.json)

A follow-up searched 16 cadences under separate p95 and maximum wait targets for each traffic trace. The 100 generated comparisons matched the independent clock replay. The selector used fewer empty reads than the three-option shortlist for 63 sets, and none of the tested cadences met the requirements for 16 sets. Across a tight burst and sporadic traffic it chose a three-second backoff cap and made 65 rather than 185 empty reads. In the idle control it chose a fixed eight-second cadence and made 13 rather than 20. An outage that exceeded the permissible wait returned no choice. The recorded local suite took 240 ms including its reference search. It assumes one FIFO consumer, a known restart and equal weight for each supplied window. [Cadence selection evidence](../rsi/evidence/constrained-queue-pace-selection.json)

Replacing large queue payloads with object references saved a modeled $2.40 on queue operations in the matched two-million-message fixture. New R2 writes turned that into $2.10 extra across the two products. Reusing existing objects kept the $2.40 saving, or a range of $1.68 to $2.40 when shared read usage was unknown. A queue-only estimate missed 31 of 90 ties or increases. The combined model matched all 90 independent calculations in 39 ms. The experiment fixes deliveries and payload demand and assumes a supplied storage footprint. It does not measure retrieval latency, durability or workload correctness. [Cross-product pricing evidence](../rsi/evidence/queue-payload-reference-total-cost.json)

A follow-up reference prototype tested overwrite, scope, expiry, retries and corrupted or missing object versions. A mutable reference violated 78 of 90 seeded contracts. Scoped immutable references with a verified lifetime, or an inline fallback, met all 90. When retention was unconfirmed, the fallback preserved payloads without an object read and restored the inline queue cost. Fetches also checked the returned bytes against the original digest. Ten controls and the seeded cases took 1 ms. The store and message dispatch were local fixtures. [Reference quality evidence](../rsi/evidence/queue-pointer-lifetime-contract.json)

Two Supabase Log Drains with 100,000 events each needed two separately rounded packages. Pooling the counts would understate charges by $0.20. A drain left configured for 24 hours with zero events modeled $1.9728 at the posted hourly rate. The 12 controls took 1 ms. The profile keeps egress separate and preserves the posted decimal rate before invoice presentation or adjustments. [Drain pricing evidence](../rsi/evidence/supabase-drain-packaged-cost.json) · [Official rates](https://supabase.com/docs/guides/platform/manage-your-usage/log-drains)

The matched two-destination model saved $20.026 per cycle with a synthetic $40 relay fee. With a $70 fee it cost $9.974 more. Pricing only the removed drain predicted savings in 52 of 90 generated cases where total costs tied or grew. The combined model matched all 90 independent calculations in 41 ms. This comparison includes both transfers and the relay itself. It does not establish that a shared relay meets delivery, latency or fault isolation requirements. [Fanout model evidence](../rsi/evidence/supabase-drain-fanout-total-cost.json)

A local SQLite trial retained one payload until both destinations advanced their own durable cursors. Peak retained payload after delivery fell from 5,000 to 2,500 bytes when both destinations lagged, and stayed at 2,500 when only one lagged. All 60 generated trials matched the copied-payload baseline on transport bytes, attempted payloads, delivery times, final effects and backpressure. Thirty-nine retained fewer bytes and 21 tied. Losing a downstream receipt still caused a repeat send in both arms. The sink fixture used stable identities to deduplicate the effect. The paired suite took 1,084 ms, including both local stores. The test covers ordered ingestion and file reopen on one host. It excluded SQLite page and WAL sizes, abrupt disk failure, concurrent writers and provider retry behavior. [Spool evidence](../rsi/evidence/shared-drain-spool-retention.json) · [OpenTelemetry Collector resilience](https://opentelemetry.io/docs/collector/resiliency/)

The file-size follow-up used SQLite 3.54.0 with 4 KiB pages. In the single-outage run, both formats retained 4,500 payload bytes and ended with a 24,576-byte database. The shared format reduced the open database-plus-WAL peak from 782,808 to 547,968 bytes. In a larger dual outage, a frequent checkpoint gave the copied format a 713,168-byte peak, below the shared format’s 1,392,568 bytes at the default threshold. The shared format had smaller combined peaks in all 30 generated trials under their matched thresholds. In 18, retained payload alone predicted a tie. Delivery, transport and backpressure matched. The suite took 1,189 ms. These are sampled file lengths from one writer and no long-lived reader. They do not establish disk allocation, write volume, latency or provider charges. [File footprint evidence](../rsi/evidence/drain-spool-file-footprint.json) · [SQLite checkpoint behavior](https://sqlite.org/wal.html#checkpointing)

The dated Vercel tariff adds image transformations and global cache read and write units to the existing account profiles. The prior meter rates stayed equal. The synthetic image quantities cost $9.40 before credit. Combined with $18 of origin transfer and a single Pro seat, the selected meters came to $27.40 after one $20 credit. Three Hobby limit crossings and a missing Pro write count left the total unknown. All 12 checks took 1 ms. The snapshot does not infer cache units or price every regional meter, legacy contract or CDN plan. [Tariff evidence](../rsi/evidence/vercel-image-optimization-tariff.json) · [Runnable example](../examples/vercel-image-workload.json)

The offline image importer retained 1,000 observed transformations and summed 50 MB of source and 12 MB of optimized bytes from synthetic exports. It kept all billed image quantities unknown and preserved the existing ordinary usage report. The 12 controls took under 1 ms at the benchmark's reporting precision. They distinguish zero from unavailable observations and reject grouped, bucketed or incompatible rows. These byte totals describe transformation activity. The comparison does not establish client transfer, billed cache units or production outcomes. [Image observation evidence](../rsi/evidence/vercel-image-observability-evidence.json) · [Runnable example](../examples/vercel-image-observations.json)

Native Vercel discovery now reads declared image controls from existing `vercel.json` content. The fixture reported 12 explicit width, quality and format combinations and a 1,200-second TTL. The 11 controls took 29 ms, kept allowlist values private, and preserved the original file reads, graph, cron links and brief report. The declared combinations describe configuration scope. Effective Next.js settings, traffic and billing require separate evidence. [Image discovery evidence](../rsi/evidence/vercel-image-declaration-evidence.json)

Guided retrieval now selects image lessons from native Vercel width declarations or an explicit image topic. Generic scans and custom transformer signals continued to return general guidance. The 12 controls took 4 ms and preserved explicit focus, the byte cap and trace attribution. Using the active lesson sets at `c7596eb` and `7ae7f44`, the pretty-printed response for a generic Vercel report fell from 3,774 to 2,246 bytes. The image fixture selected all three relevant lessons when the limit allowed them. These are serialized context bytes. [Guidance evidence](../rsi/evidence/guided-vercel-image-context.json)

The first eight high-ranked findings can repeat the same problem and hide guidance for another cost driver. Guided retrieval now examines at most 64 findings and stops after eight add new topics. The generated fixture returned the expected guidance in 100 of 100 cases, up from 33. Short inputs and the exact response byte cap still matched. The suite took 3 ms. The change is bounded by the supplied report and does not measure how often production audits contain this pattern. [Finding coverage evidence](../rsi/evidence/bounded-finding-topic-diversity.json)

A dated Vercel Flat Rate CDN assessment now checks both monthly request and transfer bounds. With 2,000 requests, 1,001 GB exceeded the included transfer capacity. More than 50,000 GB exceeded all published tiers. The calculator preserved possible and certain fit across 100 cases in 9 ms. The request-only baseline missed a higher tier or unresolved outcome in 61. The result leaves provider transitions unknown and never applies pricing while the table is stale. [CDN capacity evidence](../rsi/evidence/vercel-flat-cdn-capacity.json) · [Runnable example](../examples/vercel-flat-cdn-capacity.json)

A responsive image replay tested width choices against matched demand, permitted pixel widths and per-response byte limits. Fewer variants helped the sparse control. In the popular small-image control, using one variant instead of two increased delivery from 22 MB to 2,002 MB and raised the synthetic two-meter estimate from $0.0034 to $0.30035. Both generated sets matched their 100 independent cases. The width search reduced the model cost in 80 of the 100 feasible-workload cases, and a transform-only choice missed the optimum in 74. In the separate randomized stress set, 73 had no known configuration that fulfilled the constraints. The suite took 14 ms. It assumes one transformation per used variant and excludes cache unit charges, invoice credits and Flat Rate CDN fees. [Matched width evidence](../rsi/evidence/matched-image-width-economics.json) · [Regional prices](https://vercel.com/docs/pricing/regional-pricing/iad1)

The local responsive image replay now exposes choices that trade fewer transformations for more delivered bytes. With no rates, it preserved both choices in the popular-small fixture. Billed delivery at the supplied rate selected both widths. An explicit zero delivery rate selected the single-width configuration. All 100 cases matched the independent enumeration, and 44 had multiple choices. The suite took 15 ms. A separate local check of 255 possible configurations across 256 cohorts took about 14 ms. Verify real visual quality, cache behavior and full billing before adopting a menu. [Width frontier evidence](../rsi/evidence/unpriced-image-width-frontier.json) · [Runnable example](../examples/image-width-workload.json)

Reviewed usage intervals can now establish a budget result before the full modeled charge is known. A synthetic partial case proved at least $26 against a $20 budget and kept the upper bound unavailable. One hundred controls matched exhaustive tier, rounding and shared credit calculations. The one-third-dollar edge case compared exact arithmetic before rounding bounds for display. The suite took 16 ms and loaded account pricing metadata once per case. The quoted bounds apply to the modeled tariffs and scoped inputs. [Charge interval evidence](../rsi/evidence/monotone-usage-charge-bounds.json) · [Runnable example](../examples/reviewed-usage-bounds.json)

The optional `--require-within` gate now uses the exact interval result as the command’s exit status. The 11 external CLI controls preserved all ordinary advisory output. Only rows with a proven upper bound within budget passed. Unresolved and stale inputs failed the gate, and invalid requests retained exit code 2. The recorded suite took 826 ms across 22 child processes. [Exit status evidence](../rsi/evidence/usage-bound-budget-cli-gate.json)

A one-meter search found readings that would settle an uncertain budget. The synthetic rounded tariff fit through 14 units and exceeded at 15. An unknown second meter left the within-budget threshold unavailable while preserving the breach threshold. All 100 comparisons matched the complete grid and used 531 quote calls rather than 1,252. A trillion-unit domain required 42 calls. Already resolved cases used one. The benchmark prototype took 115 ms, including the exhaustive references. It models a single reviewed measurement range. [Threshold evidence](../rsi/evidence/budget-observation-threshold-search.json)

The local threshold command now prepares the other charges and unused credit once. It kept the prior 100 thresholds and reduced pricing metadata preparations from 531 to 100. The trillion-unit control used 41 lightweight reading checks after one preparation. All 10 named controls included independent account credits, finite rates and incomplete evidence. The paired suite took 229 ms including its older search and exhaustive controls. [Preparation evidence](../rsi/evidence/prepared-budget-reading-thresholds.json) · [Runnable example](../examples/budget-reading-workload.json)

A first-reading ranking prototype used explicit scenario weights and estimated measurement effort. At matched weights it reduced total weighted effort from 15,290 to 13,624 units and improved 44 of 100 trials. All final budget decisions matched. Changing the weights made it more expensive in two seeded trials. In a named shifted case it rose from 23 to 61 units. The local suite took 716 ms, including the independent simulated plans. These are synthetic effort units and do not establish savings for a real account. [Measurement-order evidence](../rsi/evidence/budget-reading-value-order.json)

A stricter reading-order prototype checked each reviewed outcome before recommending a change. It kept the budget result in all 100 reweighted cases, improved effort in 37 and increased it in none. Reuse of identical observed states and early rejection reduced quote calls from 5,105 to 1,858. An unobserved branch still raised the named case from 23 to 61 effort units. The paired suite took 777 ms. The evidence supports the tested outcomes and their reweighting. [Per-scenario evidence](../rsi/evidence/robust-budget-reading-order.json)

Preparing the tariffs once per scenario set preserved the selected plan and budget result in all 100 paired cases. Pricing metadata preparations fell from 1,858 to 100. The two-account control went from 28 meter curve compilations to four and prepared seven bounds evaluations with one tariff snapshot. The full paired suite took 1.54 seconds, including the independent reference and both implementations. [Prepared tariff evidence](../rsi/evidence/prepared-robust-reading-plan.json)

A conserved-total prototype priced an unknown split across known linear rates. When two counters represented the same 60 units, independent limits gave a modeled $0–$280 range. Applying the shared total yielded $40–$220 after credit, enough to decide both a $250 cap and a $30 cap. All 100 generated cases matched exhaustive allocation, and 34 of 42 independently uncertain cases became conclusive. The trillion-unit case used three capacities with no unit enumeration. The paired run took 23 ms. The prototype assumes nonoverlapping counters and common credit eligibility. [Allocation evidence](../rsi/evidence/conserved-linear-usage-charges.json)

The usage quote gate now accepts explicitly reviewed totals with those constraints. The CLI fixture tightened its $7–$287 estimate to $47–$227 and cleared a $230 cap. All 21 controls matched, including overlapping and incompatible meters, pools in separate accounts, stale prices, and a rational charge infinitesimally above its displayed lower bound. The paired suite took 79 ms. [Quote gate evidence](../rsi/evidence/reviewed-usage-partition-quotes.json)

The token importer can now pass disjoint unresolved input and cache-write totals to the same quote command. Eleven controls matched and kept the earlier token counters and partial coverage. In the synthetic handoff the lower charge rose from $80 to $140, enough to establish a $130 breach while the upper charge stayed unknown. The local replay took 71 ms, including two CLI calls. [Token handoff evidence](../rsi/evidence/token-usage-partition-handoff.json)

Compact scan and lesson output preserved the JSON payload and existing defaults in five fixtures. With `o200k_base`, a brief scan fell from 267 to 172 text tokens, and bundled route lessons fell from 188 to 117. Both tested vocabularies showed 29–40% lower text counts across the fixtures. The paired run took 1.08 seconds, including ten command invocations. The counts cover report text displayed to a tool caller. Actual agent context, billing and reuse require separate measurements. [Tokenizer evidence](../rsi/evidence/compact-context-cli-json.json) · [Vocabulary definitions](https://github.com/openai/tiktoken/blob/0.12.0/tiktoken_ext/openai_public.py)

The provider reference now links to focused guides. All 18 topic bodies and heading destinations matched the original. One index and one guide took 1,717–3,149 text tokens, down from 11,523 for the original whole reference. Selecting a guide directly from `SKILL.md` skips the index, with 85 more tokens in the entrypoint to support direct links. The paired replay took 196 ms. A mixed-provider investigation can still require several guides. [Reference-path evidence](../rsi/evidence/provider-reference-progressive-paths.json) · [Agent Skills progressive disclosure](https://agentskills.io/specification#progressive-disclosure)

Modeling, architecture comparisons and delivery replays now have separate guides. All 17 topic bodies and legacy anchors matched. Reading the skill and the comparison guide took 2,923 text tokens, while the delivery guide took 3,698 and the core model guide took 4,920. The previous combined path used 10,283. The skill entrypoint added 20 tokens. Both project-local install paths exposed the new guides. The paired replay took 379 ms. [Model reference evidence](../rsi/evidence/model-reference-progressive-paths.json)

The forecast and peak-capacity instructions now have their own routes. Reading the skill and the relevant reference used 1,842 and 1,395 text tokens respectively, down from 6,348. The general modeling path dropped to 4,369. The skill entrypoint added 31 tokens, and a second vocabulary gave similar results. All 22 original sections and heading destinations passed the 484 ms replay. These are text token counts. Agent outcomes and billed tokens were outside the test. [Focused reference evidence](../rsi/evidence/forecast-and-peak-reference-context.json)

Eight direct R2 S3 client fixtures now select the R2 service in full and brief scans of JavaScript or TypeScript. Twelve controls, including lookalike hosts and dynamic options, stayed unchanged. Existing Wrangler binding evidence, file reads and ordinary findings were preserved. The full report adds a graph edge and keeps endpoint and credential strings private. The paired suite took 75 ms. [Redacted discovery evidence](../rsi/evidence/cloudflare-r2-sdk-endpoint-evidence.json) · [Official endpoint forms](https://developers.cloudflare.com/r2/api/tokens/)

The Python follow-up found six explicit `boto3` configurations and kept 13 other cases unchanged. Full and brief scans each read and parsed the same source file once. The cases included aliases, conflicting bindings and secret-like literals. The suite took 17 ms, and the JavaScript endpoint controls still passed. [Python discovery evidence](../rsi/evidence/cloudflare-r2-boto3-endpoint-evidence.json)

An offline R2 access-log import now separates delivered events from invoices. The mixed fixture reported seven events, three Class A actions, two Class B actions, one free action and one unclassified action. One response was `304` and two lengths were missing or zero. Billing quantities stayed unknown. The 16 controls took 35 ms, including a CLI call and an unchanged adaptive-analytics report. [Partial log evidence](../rsi/evidence/r2-partial-data-access-evidence.json) · [Cloudflare log limitations](https://developers.cloudflare.com/r2/buckets/data-access-logs/)

A local failure-response prototype recovered 43 of 61 Class A quota breaches hidden by access logs across 100 generated cases. In one contention trace, the logs showed one write while 15 documented conditional failures increased the known chargeable work to 16 operations. Other failure reasons left 18 cases unresolved. The check never overstated the Class A count in the modeled traces. The paired replay took 6 ms and used synthetic status codes. [Failure evidence](../rsi/evidence/r2-hidden-failure-charge-evidence.json) · [Documented R2 failure charges](https://developers.cloudflare.com/r2/pricing/#will-i-be-charged-for-failed-requests-to-my-r2-bucket)

The importer now accepts those reviewed response groups when account, scope and window match. The mixed fixture reported 32 physical failure responses, including 18 documented Class A outcomes, 12 authentication exclusions and two unresolved outcomes. Access observations and missing billed meters stayed unchanged. The 16 controls took 39 ms, including the CLI path. [Scope and classification evidence](../rsi/evidence/r2-response-failure-handoff.json)

Full and focused scans now point to direct Next.js image value imports, including the image props helper. Six positive fixtures gained locations, four other fixtures stayed empty, and the large fixture reported 64 locations and three omitted. File reads, providers, graph, findings and compact output stayed identical. The paired suite took 27 ms. The import identifies where to check loaders and image settings before estimating usage. [Paired discovery evidence](../rsi/evidence/next-image-import-evidence.json)

A local batch-order experiment compared FIFO, tenant rotation and dominant resource share for two resource limits. It selected broader optional service in 38 of 100 generated batches, and all 99 feasible batches kept at least the FIFO completion count. One case could not fit its mandatory work. In a named replay, eight jobs served three tenants instead of one at the same usage. In the adverse replay a broader order would have completed only three jobs, so it kept FIFO at eight. The named accepted orders passed through the existing SQLite governor, and the paired suite took 24 ms. It covers already-ready batches with known costs. Global fairness, workload value, live deadlines and production contention require separate evidence. [Batch coverage evidence](../rsi/evidence/bounded-batch-service-coverage.json) · [Dominant Resource Fairness](https://www.usenix.org/conference/nsdi11/dominant-resource-fairness-fair-allocation-multiple-resource-types)

The repeated-window replay found that ordering by recent completed service could spread 12 same-cost completions evenly among three tenants. FIFO gave all 12 to one. It also found a counterexample where serving a different equal-cost job left a cheaper follow-on job unavailable, reducing total completions from three to two. The offline gate kept FIFO there and accepted rotation in only four of 100 seeded traces. All 100 matched and the suite took 16 ms. Accepted schedules preserve mandatory receipts and stay at or below FIFO usage in every modeled window. These results require a known trace and say nothing about guarantees under future arrivals. [Repeated service evidence](../rsi/evidence/repeated-window-service-coverage.json)

The structural sensitivity screen found the relevant pair in all 100 labeled fixtures without calling the price calculator. Lexical ordering missed every pair in this deliberately ordered fixture. Separate controls exposed a shared allowance crossing, a shared credit interaction and a denominator with two inputs. One structural allowance suggestion produced a zero effect at the tested endpoints. The 138 ms suite also ran the existing four-corner evaluator. A separate local check screened 4,950 possible pairs in about 2.4 ms and returned eight. The screen is a heuristic for choosing experiments. [Screening evidence](../rsi/evidence/structural-financial-pair-screening.json) · [Preliminary sensitivity experiments](https://doi.org/10.1080/00401706.1991.10484804)

Exact interval pruning removed 59 of 100 inactive allowance suggestions without removing a nonzero price interaction in the controlled sweep. It retained the separate equation and shared-credit reasons, crossings into another tariff segment or block, and cases with missing or unsupported arithmetic. The suite took 9 ms and made no quote calls. The default screen retained its previous result. [Pruning evidence](../rsi/evidence/inactive-tariff-pair-pruning.json)

The credit follow-up removed 45 of 100 suggestions using exact eligible-charge ranges, with no nonzero interaction omitted in the simulated cases. Complete usage below the credit and even partial usage known to consume the whole credit both allowed pruning. Partial usage below it and missing eligible charges kept the suggestion. The controls included rounded usage, known eligible background charges and independent nonlinear terms. The suite took 12 ms and made no quote calls. [Credit evidence](../rsi/evidence/inactive-credit-pool-screening.json)

Structured Wrangler declarations identified all seven R2 examples and excluded ten unsupported or irrelevant cases. JSON, JSONC, TOML, named environments and separate workspace projects preserved ordinary Workers discovery and source read counts. The local suite took 11 ms. Config discoveries establish possible resources, with the deployed environment and actual usage requiring separate evidence. [Binding evidence](../rsi/evidence/wrangler-r2-declaration-discovery.json)

The offline R2 Analytics importer groups reviewed action counts as Class A, Class B, free actions, or unclassified attempts. It kept a genuine zero, disclosed possible truncation and suppressed private unknown labels. In the mixed fixture it reported 23 Class A attempts and 25.5 Class B attempts from the adaptive export. All four billed operation quantities stayed unknown. Seventeen controls preserved the ordinary Workers import. The local suite took 1 ms. [Analytics import evidence](../rsi/evidence/r2-action-analytics-import.json) · [Cloudflare operations dataset](https://developers.cloudflare.com/r2/platform/metrics-analytics/#operations-dataset)

In a local listing experiment, a versioned index replaced 60 list calls with 20 reads and one publication. The scaled read-heavy model fell from $22.50 to $0.015 including index storage. An update-heavy model doubled from $4.50 to $9, and counts below both allowances saved no money. Six controls kept authorized results matched, and a stale index fell back to listing. The fixture uses a trusted writer and version source with sequential reads. Remote checks, multi-object publication, and payment effects remain outside the measurement. [Listing experiment](../rsi/evidence/r2-versioned-list-index-economics.json) · [R2 consistency](https://developers.cloudflare.com/r2/reference/consistency/)

Waiting for two authorized reads of the same version kept the scaled read-heavy result at $0.015 and brought the update-heavy projection back from $9 to the direct value of $4.50. The one-read case avoided the eager index's storage charge. Two reads still wrote an index that nobody used, and evicting the local version hint restored direct work. All eight cases matched results and permissions. The local suite took 5 ms. [Demand warmup evidence](../rsi/evidence/r2-list-index-demand-warmup.json)

Provider-atomic conditional writes can leave duplicate operation charges. In the local concurrency fixture, sixteen callers committed one object in both arms. Worker-local joining reduced 16 attempted writes and 15 verification reads to one attempt and zero reads. Dividing the same callers across four worker instances left four attempts and three verification reads. Unique objects saved no operations. The eight controls preserved payload conflicts and permissions. The suite took 22 ms, and projected charges use the dated R2 tariff with no live calls. [Contention evidence](../rsi/evidence/r2-conditional-publish-attempt-cost.json) · [Conditional write semantics](https://developers.cloudflare.com/r2/reference/consistency/#conditional-writes) · [Billing for failed requests](https://developers.cloudflare.com/r2/pricing/#will-i-be-charged-for-failed-requests-to-my-r2-bucket)

New paired benchmarks can share a runner that reads an explicit baseline revision and verifies the checkout at both boundaries. A fixture with an extra input used four Git subprocesses instead of six. Reverting a tracked edit during measurement and advancing HEAD both made a report ineligible. The harness also ignored a modified baseline copy and rejected absent committed inputs. All ten controls passed. [Evidence](../rsi/evidence/shared-frozen-benchmark-runner.json) · [Runner](../benchmarks/frozen.py)

The recorder now checks that a shared-runner baseline is an unpaired report from the exact protocol and a clean revision between the anchor and the artifact commit. Eleven previously accepted mismatches were rejected. The clean and legacy controls both retained one verifier Git call once recent history was available. [Evidence](../rsi/evidence/paired-baseline-provenance.json)

Frozen paired protocols can declare `required_evidence` by scenario. Each named row lists `measurements` and `quality_checks`; the paired reports provide numeric observations, boolean checks, or explicit `null` values. When evidence is unavailable, a clean report with `passed: false` records an inconclusive decision. A known candidate quality failure records a rejection. Sixteen controls verified explicit gaps, malformed or incomplete records, archival and deep audit. The pinned local run took 727 ms, including temporary state writes and Git calls. [Availability evidence](../rsi/evidence/incomplete-candidate-evidence.json)

## Resume

```sh
python3 scripts/rsi.py plan --seconds 30 --tokens 4000
python3 scripts/rsi.py summary
python3 scripts/rsi.py audit
python3 scripts/rsi.py audit --verify
python3 scripts/rsi.py retrieve caching bandwidth --limit 3
python3 benchmarks/rsi.py diff-scan --anchor 6f9b9a5
python3 benchmarks/rsi.py forecast --anchor 6f9b9a5
python3 benchmarks/rsi_context.py --anchor 1f6631d
python3 benchmarks/rsi_round2.py regime-confirmation --anchor c8951ef
python3 benchmarks/rsi_round2.py meter-coupling --anchor c8951ef
python3 benchmarks/rsi_round3.py reuse-sweep --anchor 4d7a61b
python3 benchmarks/rsi_round3.py event-forecast --anchor 4d7a61b
python3 benchmarks/rsi_round4.py revision-reuse --anchor dbf4698
python3 benchmarks/rsi_round4.py measurement-latency --anchor dbf4698
python3 benchmarks/rsi_coverage.py --anchor decad87
python3 benchmarks/rsi_authority.py --anchor bfa144f
python3 benchmarks/rsi_scheduler.py --anchor 9efc2c5
python3 benchmarks/rsi_concurrent.py --anchor 8db52ad
python3 benchmarks/rsi_sweep_effort.py --anchor 0eb5150
python3 benchmarks/rsi_provenance.py --anchor 56127b2
python3 benchmarks/rsi_focus_coverage.py --anchor 8528768
python3 benchmarks/rsi_policy_demand.py --anchor ee85593
python3 benchmarks/rsi_ambleout_demand.py --anchor 280862d
python3 benchmarks/rsi_brief_graph.py --anchor a96b5be
python3 benchmarks/rsi_relative_git.py --anchor 10748ea
python3 benchmarks/rsi_batch_inputs.py --anchor 2342509
python3 benchmarks/rsi_legacy_baseline.py --anchor 91f183f
python3 benchmarks/rsi_budget_crossing.py --anchor 894df2a
python3 benchmarks/rsi_sqlite_replay.py --anchor 7037d61
python3 benchmarks/rsi_sqlite_hints.py --anchor 47d2b3f
python3 benchmarks/rsi_python_iteration.py --anchor 38212e1
python3 benchmarks/rsi_memory_outcomes.py --anchor c754630
python3 benchmarks/rsi_stale_meter.py --anchor 34313e0
python3 benchmarks/rsi_evidence_audit.py --anchor 9c75e1e
python3 benchmarks/rsi_concurrent_recording.py --anchor a5fe776
python3 benchmarks/rsi_additive_windows.py --anchor 322d5d4
python3 benchmarks/rsi_cli_startup.py --anchor 700f083
python3 benchmarks/rsi_optional_pricebook.py --anchor 4d0ef8a
python3 benchmarks/rsi_route_trace.py --anchor 8854949
python3 benchmarks/rsi_python_imports.py --anchor 3fbdd6f
python3 benchmarks/rsi_paced_retry.py --anchor ef57fc3
python3 benchmarks/rsi_governor_pacing_reuse.py --anchor 77c0c03 --baseline a24a65e
python3 benchmarks/rsi_governor_retry_memo.py --anchor d73b89f --baseline f51790f
python3 benchmarks/rsi_cloudflare_import.py --anchor 8b3d923
python3 benchmarks/rsi_durable_object_tariff.py --anchor 5aa223b --baseline 397a3d4
python3 benchmarks/rsi_durable_duration.py --anchor d88d101 --baseline 2d1405a
python3 benchmarks/rsi_supabase_egress.py --anchor ad7dfe1
python3 benchmarks/rsi_deep_audit.py --anchor 6ac3fb0
python3 benchmarks/rsi_progress_summary.py --anchor 55973fa
python3 benchmarks/rsi_shared_allowance.py --anchor ac34783
python3 benchmarks/rsi_diff_impact.py --anchor 2fe13d4
python3 benchmarks/rsi_archive.py --anchor eba1f3e
python3 benchmarks/rsi_checkpoint.py --anchor 76063fe
python3 benchmarks/rsi_interval_frontier.py --anchor a87e795
python3 benchmarks/rsi_paired_frontier.py --anchor 0a77bac
python3 benchmarks/rsi_weekday_forecast.py --anchor df288e1
python3 benchmarks/rsi_guided_memory.py --anchor 42d6135
python3 benchmarks/rsi_policy_window.py --anchor beef2e3
python3 benchmarks/rsi_reused_evidence.py --anchor 6c6cb4e
python3 benchmarks/rsi_lazy_verifier.py --anchor ffdfdf7
python3 benchmarks/rsi_weekday_anomaly.py --anchor ec5c4b9
python3 benchmarks/rsi_sensitivity_effort.py --anchor 1b998fc
python3 benchmarks/rsi_pricing_clock.py --anchor 69a7055
python3 benchmarks/rsi_meter_only_policy.py --anchor 514477b
python3 benchmarks/rsi_selected_scenario.py --anchor 67c214b
python3 benchmarks/rsi_js_iteration.py --anchor c36574d
python3 benchmarks/rsi_cache_replay.py --anchor 5b83740
python3 benchmarks/rsi_cache_invalidation.py --anchor 0469abc
python3 benchmarks/rsi_policy_clock.py --anchor 1a4a54a
python3 benchmarks/rsi_batch_admission.py --anchor d2fa053
python3 benchmarks/rsi_batch_budget_state.py --anchor a2aec3e
python3 benchmarks/rsi_measured_outputs.py --anchor 9ca84d3
python3 benchmarks/rsi_cron_attribution.py --anchor e545499
python3 benchmarks/rsi_vercel_schedules.py --anchor e727ed5
python3 benchmarks/rsi_vercel_attribution.py --anchor f92cb60
python3 benchmarks/rsi_route_change_bounds.py --anchor d29f9aa
python3 benchmarks/rsi_route_rank_bound.py --anchor 627a0dc
python3 benchmarks/rsi_schedule_memory.py --anchor 5f3f587
python3 benchmarks/rsi_topic_priority.py --anchor 0937266
python3 benchmarks/rsi_write_imports.py --anchor 02c4419
python3 benchmarks/rsi_ancestry_audit.py --anchor 8be70c9
python3 benchmarks/rsi_net_precision.py --anchor 9a254ec
python3 benchmarks/rsi_decimal_bounds.py --anchor 933835a
python3 benchmarks/rsi_plan_precision.py --anchor 7cb13e4
python3 benchmarks/rsi_ambleout_attribution.py --anchor ff03f69
python3 benchmarks/rsi_policy_precision.py --anchor 687ad96
python3 benchmarks/rsi_batch_trace.py --anchor 5792b94
python3 benchmarks/rsi_batch_guidance.py --anchor d8925d5
python3 benchmarks/rsi_irregular_forecast.py --anchor f836cbb
python3 benchmarks/rsi_trace_evidence.py --anchor 23cf357
python3 benchmarks/rsi_traffic_attribution.py --anchor 6ada59d
python3 benchmarks/rsi_traffic_mix.py --anchor b63c597
python3 benchmarks/rsi_batch_settlement.py --anchor 13cc4bb
python3 benchmarks/rsi_in_flight_counts.py --anchor 3b1742e
python3 benchmarks/rsi_paired_sensitivity.py --anchor 433c5de
python3 benchmarks/rsi_reused_pair_points.py --anchor 8342c7f
python3 benchmarks/rsi_timed_cache.py --anchor 2dcb8a8
python3 benchmarks/rsi_coalescing_replay.py --anchor b4470a8
python3 benchmarks/rsi_coalescing_wait.py --anchor 761b4b2
python3 benchmarks/rsi_js_unbraced.py --anchor af0b2b0
python3 benchmarks/rsi_frozen_runner.py --anchor 2757ba3
python3 benchmarks/rsi_js_unused_closure.py --anchor 042ca16 --baseline 6f21294
python3 benchmarks/rsi_paired_baseline.py --anchor 6920910 --baseline 60a8781
python3 benchmarks/rsi_coalescing_selection.py --anchor 1ab1599 --baseline 7dbc88c
python3 benchmarks/rsi_coalescing_workers.py --anchor 6368c8b --baseline de5bb07
python3 benchmarks/rsi_coalescing_transfer.py --anchor 2067236 --baseline 809bb38
python3 benchmarks/rsi_workload_partition.py --anchor a18536f --baseline 4646bb7
python3 benchmarks/rsi_byte_cache.py --anchor c35e0b4 --baseline 0095a24
python3 benchmarks/rsi_cache_admission.py --anchor e1c16dc --baseline c4ef18b
python3 benchmarks/rsi_token_usage.py --anchor 396628d --baseline 8c1b5f2
python3 benchmarks/rsi_prompt_shortening.py --anchor a3044bd --baseline edf02b6
python3 benchmarks/rsi_cache_idle_expiry.py --anchor 7e6bfbe --baseline 8179b80
python3 benchmarks/rsi_cache_age_cap.py --anchor 7352694 --baseline 9dedaa4
python3 benchmarks/rsi_cache_fit_sharing.py --anchor c0abc35 --baseline 514be0c
python3 benchmarks/rsi_cache_residency.py --anchor ab7d2e1 --baseline ec4c748
python3 benchmarks/rsi_cache_retention_cost.py --anchor 38cf3bd --baseline 3c8dd44
python3 benchmarks/rsi_paired_net_value.py --anchor 2c6a13d --baseline 08202bf
python3 benchmarks/rsi_evidence_completeness.py --anchor 2e3b12d --baseline d93522d
python3 benchmarks/rsi_feasible_scheduler.py --anchor dcadd23 --baseline c3d0ec1
python3 benchmarks/rsi_multi_order_scheduler.py --anchor 45f4eec --baseline 2e321ab
python3 benchmarks/rsi_partitioned_cache.py --anchor 2585b12 --baseline 6ef8c73
python3 benchmarks/rsi_cache_allocation_transfer.py --anchor 3826886 --baseline fe703fe
python3 benchmarks/rsi_scenario_regret.py --anchor 8eb3229 --baseline 2fa6030
python3 benchmarks/rsi_regret_dependence.py --anchor bd53c79 --baseline da75af6
python3 benchmarks/rsi_js_timer_scope.py --anchor 2a71b89 --baseline feb2fdb
python3 benchmarks/rsi_js_scan_anchors.py --anchor ef171da --baseline aabbfa6
python3 benchmarks/rsi_js_file_precheck.py --anchor c89d7e2 --baseline b28a5c0
python3 benchmarks/rsi_external_checkpoint.py --anchor ba32f17 --baseline e4bcc1f
python3 benchmarks/rsi_external_read_hint.py --anchor 6bf1f88 --baseline 3fcea87
python3 benchmarks/rsi_unreported_headroom.py --anchor 1868ec4 --baseline e94d7bf
python3 benchmarks/rsi_priced_headroom.py --anchor bf891f2 --baseline 6dfc50c
python3 benchmarks/rsi_reporting_gap_transfer.py --anchor 8c35f3b --baseline 58cca44
python3 benchmarks/rsi_conditional_headroom.py --anchor d2bd259 --baseline 23eb001
python3 benchmarks/rsi_reuse_forecast_quotes.py --anchor 8830a04 --baseline e348d99
python3 benchmarks/rsi_supabase_default_select.py --anchor cd14ae6 --baseline 3eed9d7
python3 benchmarks/rsi_supabase_head_projection.py --anchor 1e9a989 --baseline 363fb50
python3 benchmarks/rsi_supabase_embedded_projection.py --anchor 709fd5b --baseline f0a082f
python3 benchmarks/rsi_supabase_exact_count.py --anchor 2d1f1b2 --baseline 4cc4e24
python3 benchmarks/rsi_postgres_plan.py --anchor 0a3c588 --baseline 0105e42
python3 benchmarks/rsi_postgres_plan_policy.py --anchor 7ab8b52 --baseline 94c1be2
python3 benchmarks/rsi_postgres_index_write_cost.py --anchor 05aae4f --baseline 6c38597
python3 benchmarks/rsi_postgres_plan_wal.py --anchor 0394e25 --baseline cfd52e5
python3 benchmarks/rsi_route_memory.py --anchor 686eeae --baseline 74c633f
python3 benchmarks/rsi_trace_lesson_topics.py --anchor fcd72bb --baseline 2a85ee4
python3 benchmarks/rsi_meter_window_bounds.py --anchor bc6afa2 --baseline 9d2d16e
python3 benchmarks/rsi_disjoint_window_speed.py --anchor 6013d19 --baseline fe22f6a
python3 benchmarks/rsi_surrounding_meter_windows.py --anchor 3bb0fd4 --baseline d66aa1b
python3 benchmarks/rsi_bounded_usage_policies.py --anchor 5a7b2ff --baseline 9b860f7
python3 benchmarks/rsi_reconciled_policy_export.py --anchor c303d16 --baseline 76f195c
python3 benchmarks/rsi_identifying_meter_windows.py --anchor 7462abf --baseline 3f60c18
python3 benchmarks/rsi_least_effort_meter_plan.py --anchor 73b6974 --baseline e046a91
python3 benchmarks/rsi_decision_first_collection.py --anchor 1c39e7c --baseline 38b92d9
python3 benchmarks/rsi_batch_history.py --anchor ffb65a5 --baseline d82b9e1
python3 benchmarks/rsi_batch_receipt_lookup.py --anchor 0585f60 --baseline 66f689d
python3 benchmarks/rsi_grouped_receipt_writes.py --anchor 82b2e45 --baseline ec78c4b
python3 benchmarks/rsi_grouped_admission_writes.py --anchor f04db02 --baseline bece490
python3 benchmarks/rsi_ledger_lifecycle.py --anchor 2f5403e --baseline 6687a82
python3 benchmarks/rsi_deadline_batches.py --anchor c5351b7 --baseline b34a1a8
python3 benchmarks/rsi_batch_wait_cap.py --anchor 00b5c5a --baseline b071414
python3 benchmarks/rsi_bounded_async_tasks.py --anchor 712d499 --baseline d1d83de
python3 benchmarks/rsi_async_gather_signal.py --anchor 6ffbdb2 --baseline b0697c7
python3 benchmarks/rsi_async_failure_contract.py --anchor cf2ee89 --baseline f561b41
python3 benchmarks/rsi_messages_token_import.py --anchor 722edd4 --baseline 3b90b8e
python3 benchmarks/rsi_responses_token_import.py --anchor 0d208e1 --baseline eb633fb
python3 benchmarks/rsi_partial_token_bounds.py --anchor 1e7762e --baseline 1ec6298
python3 benchmarks/rsi_response_token_residual.py --anchor 5b43b59 --baseline 25b1b77
python3 benchmarks/rsi_conditional_payload.py --anchor 8ad8db3 --baseline 03b1134
python3 benchmarks/rsi_lazy_http_validator.py --anchor 61a45df --baseline 8b3fe79
python3 benchmarks/rsi_http_validator_replay.py --anchor af9298c --baseline 20458e7
python3 benchmarks/rsi_scoped_http_validator.py --anchor 05e075a --baseline a92b34a
python3 benchmarks/rsi_audit_blob_batch.py --anchor e0477c5 --baseline 66509c8
python3 benchmarks/rsi_local_audit_git.py --anchor b72f789 --baseline beabded
python3 benchmarks/rsi_local_diff_git.py --anchor 9546c74 --baseline d8f01eb
python3 benchmarks/rsi_audit_history_frontier.py --anchor 0f039c8 --baseline ea9532d
python3 benchmarks/rsi_prefix_compression.py --anchor d32f332 --baseline ed41ad4
python3 benchmarks/rsi_compression_verdicts.py --anchor 91a872d --baseline 750dd9b
python3 benchmarks/rsi_policy_invocations.py --anchor 3fd2bd7 --baseline 37e5e0d
python3 benchmarks/rsi_postgres_function_evidence.py --anchor b619871 --baseline 7c06187
python3 benchmarks/rsi_postgres_inclusive_time.py --anchor b64f31d --baseline 66d586d
python3 benchmarks/rsi_postgres_self_time.py --anchor accf9b0 --baseline 125685a
python3 benchmarks/rsi_billing_increments.py --anchor 9f85068 --baseline 9e8beac
python3 benchmarks/rsi_cloudflare_r2_prices.py --anchor b78d377 --baseline 8ef26f0
python3 benchmarks/rsi_r2_binding_discovery.py --anchor a3a9880 --baseline 9013b41
python3 benchmarks/rsi_r2_operations_import.py --anchor 8a2347d --baseline 9a9f7a7
python3 benchmarks/rsi_r2_listing_economics.py --anchor 9e0d0b3 --baseline 548a57c
python3 benchmarks/rsi_r2_index_warmup.py --anchor e5cc3e0 --baseline 023f82c
python3 benchmarks/rsi_r2_publish_contention.py --anchor 8334dc1 --baseline 403d1c6
python3 benchmarks/rsi_ambleout_response_coverage.py --anchor 34acf5b --baseline 354e003
python3 benchmarks/rsi_workload_digest.py --anchor bc20a0a --baseline 078454c
python3 benchmarks/rsi_workload_digest_exports.py --anchor d198f56 --baseline 63da7e8
python3 benchmarks/rsi_cache_version_refresh.py --anchor e750d4f --baseline e2cacb8
python3 benchmarks/rsi_cache_probe_budget.py --anchor 1fc2b00 --baseline 0c45464
python3 benchmarks/rsi_marginal_meter_price.py --anchor f1e3f9f --baseline 9ad9314
python3 benchmarks/rsi_rounded_marginal_price.py --anchor e34b0ce --baseline b91b60a
python3 benchmarks/rsi_marginal_credit_bounds.py --anchor 4247151 --baseline 828dd77
python3 benchmarks/rsi_record_lock_duration.py --anchor 00e33d1 --baseline 932a4d8
python3 benchmarks/rsi_checked_worktree.py --anchor 8a51f88 --baseline 227f9e7
python3 benchmarks/rsi_joint_marginal_credit.py --anchor 04fa211 --baseline c5b0413
python3 benchmarks/rsi_joint_credit_frontier.py --anchor 629f6d3 --baseline d7b8d9a
python3 benchmarks/rsi_contested_credit_decision.py --anchor 31d8f79 --baseline 0870c19
python3 benchmarks/rsi_rounded_forecast_precision.py --anchor 02db5e6 --baseline b9e886b
python3 benchmarks/rsi_model_retry_clamp.py --anchor 9a0db02 --baseline 9670b30
python3 benchmarks/rsi_nested_retry_signal.py --anchor b89dc3b --baseline 91a49c8
python3 benchmarks/rsi_retry_outer_policy.py --anchor 6b151ec --baseline 568ca04
python3 benchmarks/rsi_model_attempt_boundary.py --anchor 0f7e3e6 --baseline d8ddeea
python3 benchmarks/rsi_async_attempt_scope_exit.py --anchor 4abc7f9 --baseline 53c1dbd
python3 benchmarks/rsi_model_operation_deadline.py --anchor e7af33a --baseline 1f558b7
python3 benchmarks/rsi_transport_deadline.py --anchor 10eccb0 --baseline 0fd7654
python3 benchmarks/rsi_r2_daily_storage_peak.py --anchor c7cd86b --baseline 5d5080d
python3 benchmarks/rsi_r2_minimum_residency.py --anchor a5782b8 --baseline 1e1d89b
python3 benchmarks/rsi_r2_storage_class_switch.py --anchor 2179350 --baseline 503ee03
python3 benchmarks/rsi_shared_unknown_delta.py --anchor b409a64 --baseline 994a183
python3 benchmarks/rsi_unknown_meter_position.py --anchor c1e9446 --baseline fe04ae5
python3 benchmarks/rsi_reviewed_meter_ranges.py --anchor c2ba28e --baseline 136bac0
python3 benchmarks/rsi_block_decision_question.py --anchor 458a5b7 --baseline 628e559
python3 benchmarks/rsi_historical_lookup.py --anchor 007a27c --baseline 28d839a
python3 benchmarks/rsi_cloudflare_observability_pricing.py --anchor a0d0f9a --baseline 506a224
python3 benchmarks/rsi_observability_retention.py --anchor f78a944 --baseline 9bed235
python3 benchmarks/rsi_wrangler_observability.py --anchor 7edd848 --baseline 1f9ee36
python3 benchmarks/rsi_outcome_telemetry.py --anchor 7a29e3b --baseline 028b3f5
python3 benchmarks/rsi_telemetry_snapshot.py --anchor 8fac84c --baseline 7912096
python3 benchmarks/rsi_telemetry_policy_gate.py --anchor c0dec63 --baseline 2ba0a9a
python3 benchmarks/rsi_cumulative_outcomes.py --anchor a1485ca --baseline 5a042d6
python3 benchmarks/rsi_outcome_counter_import.py --anchor 95e793e --baseline 20404a9
python3 benchmarks/rsi_bounded_unit_policy.py --anchor 9cbe3a3 --baseline a109924
python3 benchmarks/rsi_bounded_ratio_policy.py --anchor fddcd9a --baseline 3921794
python3 benchmarks/rsi_conserved_outcome_ratios.py --anchor c9fa8ee --baseline 182b1e8
python3 benchmarks/rsi_audit_shared_worktree_reads.py --anchor 87e8553 --baseline 242cba3
python3 benchmarks/rsi_lazy_audit_history.py --anchor 6667688 --baseline 0628a39
python3 benchmarks/rsi_d1_row_metadata.py --anchor 73344a8 --baseline afae0a6
python3 benchmarks/rsi_d1_storage_prices.py --anchor 29f005e --baseline a22f1c3
python3 benchmarks/rsi_d1_binding.py --anchor 4000520 --baseline 30c3d6a
python3 benchmarks/rsi_matched_demand_sweep.py --anchor 0422c95 --baseline 90111ba
python3 benchmarks/rsi_matched_sweep_compile.py --anchor b45de4e --baseline 8422fb0
python3 benchmarks/rsi_affine_bill_crossover.py --anchor 1bf94aa --baseline 2a85710
python3 benchmarks/rsi_meter_demand_prices.py --anchor 0e70b32 --baseline dc17c12
python3 benchmarks/rsi_exact_workload_axis.py --anchor 41efa39 --baseline ebe9136
python3 benchmarks/rsi_joint_affine_curves.py --anchor d7f42e5 --baseline 0478e20
python3 benchmarks/rsi_joint_workload_axis.py --anchor 37ee654 --baseline 8add314
python3 benchmarks/rsi_constant_cost_workload.py --anchor 88ac703 --baseline 5e94a75
python3 benchmarks/rsi_rounded_crossover_bounds.py --anchor e32f297 --baseline 6eb5077
python3 benchmarks/rsi_rounded_crossover_segments.py --anchor 3237392 --baseline b82c726
python3 benchmarks/rsi_rounded_workload_axis.py --anchor e425668 --baseline 06a5c05
python3 benchmarks/rsi_rounded_curve_reuse.py --anchor 1373091 --baseline 76bc712
python3 benchmarks/rsi_cloudflare_queues_pricing.py --anchor 952fe33 --baseline 7165cca
python3 benchmarks/rsi_queue_message_chunks.py --anchor 3872b7b --baseline a37083d
python3 benchmarks/rsi_queue_ack_isolation.py --anchor d168aff --baseline d30b21c
python3 benchmarks/rsi_queue_pointer_economics.py --anchor d78fba1 --baseline 6f152f8
python3 benchmarks/rsi_queue_pointer_contract.py --anchor b16166a --baseline fe7d1e7
python3 benchmarks/rsi_supabase_log_drain_pricing.py --anchor 95540b2 --baseline 71d2917
python3 benchmarks/rsi_supabase_drain_fanout.py --anchor b648092 --baseline 6646edd
python3 benchmarks/rsi_metered_lesson_scope.py --anchor de5f5a9 --baseline 1929cab
python3 benchmarks/rsi_wrangler_queue_discovery.py --anchor 6eada95 --baseline b8be27b
python3 benchmarks/rsi_queue_analytics_import.py --anchor 1b59a43 --baseline 59e5916
python3 benchmarks/rsi_queue_action_attribution.py --anchor 4951aca --baseline dd153b5
python3 benchmarks/rsi_site_price_provenance.py --anchor e5a6631 --baseline 3ffdba4
python3 benchmarks/rsi_lesson_byte_budget.py --anchor b6b64d6 --baseline 6887676
python3 benchmarks/rsi_empty_queue_pacing.py --anchor e49fa87 --baseline 5f61704
python3 benchmarks/rsi_queue_pace_selection.py --anchor 590c3b6 --baseline 03685d2
python3 benchmarks/rsi_shared_drain_spool.py --anchor 1603453 --baseline 11a08dc
python3 benchmarks/rsi_vercel_image_pricing.py --anchor 94ad79d --baseline 7153423
python3 benchmarks/rsi_vercel_image_observability.py --anchor 2271c9d --baseline 3e968da
python3 benchmarks/rsi_vercel_image_discovery.py --anchor 8ab49af --baseline b35b220
python3 benchmarks/rsi_vercel_image_context.py --anchor 30796d4 --baseline 03ccf67
python3 benchmarks/rsi_finding_topic_diversity.py --anchor 0fcfb78 --baseline f131cb2
python3 benchmarks/rsi_drain_spool_files.py --anchor 46d3cbb --baseline 8d7b9a4
python3 benchmarks/rsi_vercel_flat_cdn.py --anchor ba28e16 --baseline ebd640e
python3 benchmarks/rsi_image_width_mix.py --anchor 762ac85 --baseline 5ad94af
python3 benchmarks/rsi_image_width_frontier.py --anchor 2efd3c6 --baseline 8b87ed5
python3 benchmarks/rsi_pinned_protocol_reads.py --anchor 785a41d --baseline a60e2f5
python3 benchmarks/rsi_bounded_pin_reads.py --anchor e6957e4 --baseline 83204c9
python3 benchmarks/rsi_bounded_usage_quotes.py --anchor f77adb9 --baseline b0e7713
python3 benchmarks/rsi_batch_service_coverage.py --anchor 01ce177 --baseline 04d8fd3
python3 benchmarks/rsi_repeated_window_service.py --anchor f1999a2 --baseline c417d74
python3 benchmarks/rsi_interaction_screening.py --anchor 5750fc8 --baseline ca7d5c0
python3 benchmarks/rsi_inactive_tariff_screen.py --anchor d2c355d --baseline 67759d9
python3 benchmarks/rsi_inactive_shared_credit.py --anchor 27bc7a1 --baseline 5dbed29
python3 benchmarks/rsi_usage_budget_cli_gate.py --anchor 0347517 --baseline 1e4494b
python3 benchmarks/rsi_budget_observation_threshold.py --anchor eeeb0d8 --baseline 747c0aa
python3 benchmarks/rsi_budget_threshold_preparation.py --anchor f0069e1 --baseline 9c6d475
python3 benchmarks/rsi_budget_reading_value.py --anchor 4113b64 --baseline 7ebe4e5
python3 benchmarks/rsi_robust_reading_order.py --anchor bc2747f --baseline 3ebed7b
python3 benchmarks/rsi_prepared_reading_plan.py --anchor b2a4dae --baseline 0c04b33
python3 benchmarks/rsi_next_image_imports.py --anchor fd8b2e5 --baseline d1280e6
python3 benchmarks/rsi_short_plan_search.py --anchor 4576892 --baseline 81d21f7
python3 benchmarks/rsi_conserved_usage.py --anchor 914a7da --baseline c27e8d1
python3 benchmarks/rsi_usage_partitions.py --anchor 96a7b1b --baseline a17525a
python3 benchmarks/rsi_token_partitions.py --anchor e98be4d --baseline dab062c
python3 benchmarks/rsi_compact_tool_json.py --anchor 8a3ada3 --baseline 8e1ef22
python3 benchmarks/rsi_provider_reference_paths.py --anchor 7f4c846 --baseline 7731d05
python3 benchmarks/rsi_model_reference_paths.py --anchor 0654a66 --baseline 6c19ee1
python3 benchmarks/rsi_forecast_capacity_context.py --anchor b3813d6 --baseline 884f523
python3 benchmarks/rsi_archived_lesson_search.py --anchor 57cb716 --baseline 98f57a3
python3 benchmarks/rsi_legacy_lesson_snapshots.py --anchor c8aed65 --baseline d438a88
python3 benchmarks/rsi_r2_sdk_endpoint.py --anchor 5303140 --baseline d2290e6
python3 benchmarks/rsi_r2_boto3_endpoint.py --anchor 311a569 --baseline e7a1627
python3 benchmarks/rsi_r2_access_log.py --anchor fb1a7c7 --baseline b4123ab
python3 benchmarks/rsi_r2_hidden_failures.py --anchor 486fe09 --baseline 830c9c2
python3 benchmarks/rsi_r2_failure_handoff.py --anchor 04ea060 --baseline ceb43e7
```

The two-backend runtime suites use Psycopg 3 in the selected Python environment and PostgreSQL's `initdb`, `pg_ctl` and `psql`. They use disposable databases over private local sockets.

The model retry transport suites use OpenAI Python 3.61.0 and HTTPX2 2.17.0 in the selected test environment. The core skill and static scan use the standard library.

The optional CLI and reference context benchmarks use `tiktoken` 0.12.0. In that environment, cache the two public vocabularies once with `python3 -c 'import tiktoken; tiktoken.get_encoding("o200k_base"); tiktoken.get_encoding("cl100k_base")'`. Run the pinned benchmarks with the same cache. The replays check the cached vocabularies and disable fetches during measurement. Frugal's scan and retrieval commands use the standard library to format their output.

1. Start with [state.json](../rsi/state.json). Reprioritise queued hypotheses with explicit planning estimates. Each score is expected benefit plus information value, less costs and risk. The planner maximizes the sum for up to 12 feasible experiments. Larger queues compare plans ordered by value, value per second and value relative to the tighter budget. The scheduler skips completed work and defers paid and high-risk experiments. Set time, context, and result-count budgets before running work. The plan supports manual execution.
2. Retrieve a few [lessons](../rsi/knowledge.json) by matching tags and read the attached evidence if it affects the decision. The shared state and memory each cap active entries at 64. Review stale lessons, consolidate overlap and move old detail into Git history. Keep confidential raw data outside the repository. Public evidence here contains local fixture summaries or previously sanitised counters.
3. Freeze the protocol version, workload, quality controls and runner in Git before candidate changes. Keep a pre-change baseline and use an isolated candidate commit or worktree. Include failures, bursts, cold demand and comparable control cases when relevant. For wider comparison use [the paired trial harness](../benchmarks/README.md#matched-coding-agent-trials). The prepared agent arms have yet to be run.
4. Run the pinned harness from a clean checkout with its Git history. For exact historical reproduction, check out the report's `candidate_base` in a temporary worktree. For new paired suites, import `benchmarks.frozen_checked.run` and register its `INPUTS` along with any workload fixtures. Capture its output outside the checkout first. Save reviewed, sanitised JSON under `rsi/evidence/`, then run `python3 scripts/rsi.py record <id> rsi/evidence/<report>.json` for a registered suite. Recorder invocations serialize final checkpoint writes. Coordinate manual state edits separately. The validator checks ancestry, pinned files, expected workloads, the result and the suite's worktree receipt. Preserve failures or inconclusive evidence and revert failed candidate changes.
5. Re-run the normal test suite and preserve execution semantics. Use [the net-value check](../references/rsi.md) when measurements or credible prices are available. It accounts for operating, experiment, implementation and maintenance costs over the same scope and period. Stop when the upper net estimate is non-positive. When bounds straddle zero, collect only evidence valuable enough to justify its cost.

The [initial protocol](../rsi/protocol-v1.json) and [compact report protocol](../rsi/context-protocol-v1.json) are reviewed contracts. Candidate changes should never edit their acceptance criteria, fixtures, or benchmark runner to pass. Compare to their pinned Git revisions. New acceptance rules belong in a separately reviewed protocol version with a separate baseline. Broader product requirements, privacy, access, and human approval still require review beyond the suite.

## Next investigations

1. Use grouped route reports to avoid repetitive lesson retrieval when routes share costs.
2. Bring an approved trace before drawing a production-specific conclusion about concurrency, revocation, or caching.
3. Revisit a persistent repository index only when measured repeated audits justify its cost.
