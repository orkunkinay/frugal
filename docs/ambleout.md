# Ambleout case study

Ambleout is a Next.js events catalogue. Its historical code rendered public listing routes dynamically against Postgres. The checkout's prior investigation identified Supabase as the database host, and a generic Postgres SDK is all the clean historical checkout reveals to Frugal. Infrastructure discovery correctly identified Vercel once inspected in the linked checkout. Source references to an AI SDK belong to a broader application and agent-runner inventory. They do not explain the observed serving costs.

## Evidence from production

The reported allowance incident was 18.46 GB Fast Origin Transfer against 10 GB, roughly 550,000 function invocations, 592,000 CDN requests and 3 hours 27 minutes of active CPU.

Frugal independently queried **Vercel production Observability from 2026-11-24 00:00 UTC to 2026-11-30 14:00 UTC** using a linked CLI. The distinct observation window measured 19,558,086,731 outbound function bytes (19.558 GB), 586,959 function invocations, 611,997 CDN requests and 3.572 active CPU hours. These are Observability aggregates, with a different scope and window from the original allowance incident. The CLI import is reproducible from [sanitized summary counters](../benchmarks/fixtures/ambleout/vercel.json).

| Listing route | Function invocations | Outbound origin bytes |
| --- | ---: | ---: |
| `/whats-on/[when]` | 238,706 | 8,933,666,782 |
| `/category/[slug]` | 198,376 | 4,590,624,178 |
| `/area/[slug]` | 126,800 | 4,783,024,611 |
| **Three listing routes** | **563,882 (96.1%)** | **18,307,315,571 (93.6%)** |
| **Outside the three listed routes** | **23,077** | **1,250,771,160** |

Frugal rechecked this split offline by pairing the documented route rows with the archived independent totals for the same UTC window. The remaining 1.251 GB is observed outbound function data that the three rows do not explain. The grouped rows come from the published case table and the ungrouped summary comes from the saved CLI data. This establishes the arithmetic and date scope. It supplies no invoice attribution and no after-change production reading. [Structured route rows](../benchmarks/fixtures/ambleout/vercel-routes.json) · [Reconciliation evidence](../rsi/evidence/ambleout-archived-routes.json)

Vercel labeled 584,102 requests `MISS`, about 95.4% of total CDN requests. The earlier analysis recorded GPTBot, GoogleOther, and ClaudeBot as dominant named crawler traffic. The independent query above verifies route concentration and cache misses. Crawler classification comes from the earlier analysis in the application checkout (`docs/cost/ROOT_CAUSE.md`).

The baseline at `54e70795` contains `await searchParams` in the three Next.js pages. Frugal flagged all three (`area/[slug]` line 30, `category/[slug]` line 37, `whats-on/[when]` line 59), consistent with the earlier investigation's production `private, no-store` evidence. Linked, crawlable facet combinations expanded the expensive URL set. At `f10d5f1c`, the three canonical listing pages had no such warning and all three filtered `/r/` variants still had one. All nine traces could reach a Postgres dependency. The trace identifies possible work. The replay and production measurements establish when and how often work happens. Supabase egress remains unquantified. [Archived source trace](../rsi/evidence/ambleout-route-graph.json)

## Options and modeled consequences

| Architecture | Resource model | Product and operational trade-offs |
| --- | --- | --- |
| Dynamic on visit | Listing requests × per-render origin bytes, DB rows and CPU. At the associated Vercel window, listing invocations averaged around 32.5 KB outbound. | Supports arbitrary fresh filters, while every cache miss consumes origin. |
| Shared cache for filtered HTML | Listing requests × unique/missed fraction × per-render units, plus cache overhead. | Helps repeated URLs and can preserve server-side rendering. Large sets of distinct facet URLs limit reuse. Confirm public/private isolation. |
| Static canonical pages with bounded dynamic filters and refresh | Dynamic filtered visits × miss units + publication events × regeneration units + CDN/storage. | Preserves canonical pages for search, with freshness determined by timer or event delivery and monitored fallback. Apps need correct filter paths and a strategy for invalidation. |
| Published data with client-side filtering | Change events × snapshot build cost + dataset delivery and updates × bytes. | Reduces origin compute per visit and can move cost to CDN transfer, client CPU, and offline freshness. Large initial datasets may hurt mobile users. |

The existing application implements a static-first approach with filtered routing and staggered regeneration. Frugal re-applied a resource gate to the archived local HTTP runs. It did not need a second implementation of the same optimization.

The [conditional workload](../benchmarks/fixtures/ambleout/workload.json) uses 600,000 visits in a month to compare the listing paths under the same demand. Using 32.5 KB of origin response per render, an all-dynamic path would produce 19.50 GB of outbound transfer. A static-first scenario with 10% dynamic visits and 3,000 regenerations would produce about 2.05 GB under those assumptions. At six million visits, the same static-first assumptions produce about 19.60 GB. These scenarios omit other meters and accounts' shared usage. Validate the dynamic fraction, regeneration charge path and database bytes before using the projections to choose a plan.

## Local replay

The original application benchmark built both variants and ran the traffic locally. It used real response bodies and headers while simulating the CDN, including warm cache reuse without TTL expiry. Frugal reads the [archived replay counters](../benchmarks/fixtures/ambleout/replay.json) from application commit `b98c34b7`. [The replay policy](../benchmarks/fixtures/ambleout/frugal.json) requires at most 1,500 origin bytes per replay request and 70 origin invocations per scenario. It requires at least 80% cache hits and zero omitted responses. All four archived baseline workloads fail, and all four current workloads pass.

| Replay | Origin invocations | Origin MB (decimal) |
| --- | ---: | ---: |
| Crawler respecting robots | 1,136 → 35 | 22.77 → 0.52 |
| Crawler ignoring robots, first visit | 1,161 → 2 | 24.00 → 0.02 |
| Crawler ignoring robots, repeat | 1,161 → 2 | 24.00 → 0.02 |
| Human visits, 40 sessions | 480 → 9 | 28.70 → 0.63 |

The robots-respecting flow made 1,500 requests on baseline and 1,209 on the current implementation. Fewer reachable links are part of that result. The other three flows had equal request counts and passed the origin regression check. Frugal also reconciled the archived request totals with modeled origin invocations and cache hits. All eight before and after runs accounted for every response. The benchmark counts 404 responses and omits other HTTP errors. Request identities and response equivalence remain unverified. Full CDN, database, regeneration and billing overhead remain unmeasured. [Matched demand evidence](../rsi/evidence/ambleout-demand.json) · [Response accounting evidence](../rsi/evidence/ambleout-classified-replay-coverage.json)

Reproduce the gate with `python3 benchmarks/run.py`. With the Ambleout checkout and its local database available, the original application benchmark can produce a fresh replay via `npm run cost:bench`, as described in its `docs/cost/BENCHMARKS.md`. For a rollout, compare the same routes and equivalent observation windows, confirm crawler and human responses, and track errors, freshness, regeneration, database egress and full invoice totals. Consider a bounded worker-side refresh reservation only after measuring refresh work. Place cache and authorized edge controls before metered origin when possible. No guard, billing change, or deployment was applied to Ambleout.

To reproduce the source check from a local Ambleout checkout with both commits, run `python3 benchmarks/rsi_ambleout_source.py --application /path/to/ambleout --anchor 0457701`. The runner copies supported source from the two commits into temporary directories and publishes only counts and route signals.


## What the improvement loop carries forward

The same 561-request human replay is an appropriate first comparison for this serving change. The crawler flow that respected site rules followed fewer links after the change. Keep that effect separate from the reduction in bytes and work for a matched request stream. The improvement queue calls for a matched replay that records origin, database, cache and regeneration costs together. That experiment has yet to run. [Frugal’s improvement history](rsi.md)


Frugal replayed the archived counters through the coverage check. It matched 586,959 observed invocations but could not establish billed origin transfer or database egress for that exact window. The replay did not query production or establish a complete bill. [Coverage evidence](../rsi/evidence/usage-coverage.json)
