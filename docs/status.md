# Capability status

| Capability | Status |
| --- | --- |
| Skill package | Agent Skills frontmatter and progressive references, local link installer for Codex and Claude Code. Runtime activation across clients remains unmeasured. |
| Evidence loop | On-demand local planning, tagged memory, pinned evaluation, manual result recording and net-value bounds. Agent trials, invoice savings and automatic rollout remain unverified. |
| Discovery | Optional changed-file focus and ranked brief output. Bounded JavaScript/TypeScript signals and Python AST, relative imports, basic TypeScript aliases, and a provider registry. Entry points and operation signals are heuristic. Computed imports, inherited alias configs, custom wrappers, cross-process tracing and generalized taint or cost proofs are outside coverage. |
| Pricing | Deterministic monthly marginal tiers, fixed fees, scoped credits, allowances, freshness and overrides. Limited dated Vercel, Supabase and Cloudflare catalog. Full price book sync, tax, FX, per-day provider allowances, replica computation and plan-change proration are outside coverage. |
| Forecasting | Cumulative meter projections, scenario range, threshold and simple anomaly flags. Root-cause attribution needs actual route and client dimensions. Sparse projections and cache regime changes can have large errors. |
| Matched cost comparison | Compare paired projected scenarios at equal specified demand, with per-meter charges and incomplete-price flags. Quality equivalence and complete billing scope require caller evidence. |
| Usage integration | Verified ungrouped offline Vercel import and generic normalized samples. Supabase and Cloudflare use documented manual export and normalization. No authenticated background polling. |
| Regression testing | Explicit versioned policies, whole-workload modeled and measured baselines, diff review and exit-code gates. No automatic proof of comparable workloads. CI requires integration with the app's replay and deployment controls. |
| Runtime | Generated Python module with SQLite and an optional existing PostgreSQL ledger. Distributed test used one local primary and multiple application instances. Edge deployments, provider-native rules, multi-primary replication, external queue recovery, shadow rollout and billing reconciliation need application integration. |
| Validation | Unit and integration tests, two small labeled repositories, synthetic replay, benchmark of concurrent reservations, and Ambleout case study. A/B/C agent trials and post-change production costs are unmeasured. |

## Troubleshooting

- **The agent did not activate Frugal.** Check the canonical link and start a new session. Use `$frugal` in Codex or `/frugal` in Claude Code. Call the scripts directly for deterministic checks.
- **An install already exists.** Inspect the link and its origin. The installer refuses to replace an existing entry. The same checkout can remove its own link with `--remove`.
- **The price is unknown.** Inspect missing meters, exceeded capped allowances, coverage and stale-price indicators. Supply reviewed rates or leave the total unknown and gate on resource units.
- **A check fails with an unknown value.** Confirm units, coverage, baseline, scenario, and whether a denominator is zero. An unknown budget check intentionally fails closed.
- **A Git diff is empty or errors.** Fetch the base commit through your normal workflow, run the scan inside the checkout and name the intended ref. The scanner compares the working tree to that commit and includes untracked nonignored paths.
- **Admissions remain deferred.** Review the cycle clock, paced headroom, the external usage estimate and unresolved admissions. Keep the ledger while reconciling. A timeout can leave a successful reservation, so look up the same key before retrying.
