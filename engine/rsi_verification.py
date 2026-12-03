"""Pinned experimental acceptance checks, loaded for evidence verification."""

import hashlib
import json
from subprocess import SubprocessError

from .data import commit_hash, decode_json, identifier, number, versioned


BASELINE_FREE_SUITES = {"forecast", "regime-confirmation"}
HISTORICAL_BASELINES = {
    "diff-scan": "6f7ee518db26e7d51bf33f53daed9ff3a56082e7",
    "context": "8050bebbfebc0873e4c142d0a1a93885e9bdef22",
}
FROZEN_INPUTS = {
    "forecast-and-peak-reference-context": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                            "engine/git_access.py", "benchmarks/rsi_model_reference_paths.py",
                                            "benchmarks/rsi_provider_reference_paths.py"),
    "serial-worker-headroom-scheduling": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                           "engine/git_access.py", "benchmarks/rsi_phase_headroom.py"),
    "reuse-shared-headroom-profile": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                      "engine/git_access.py"),
    "joint-phase-headroom-scenarios": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                       "engine/git_access.py", "benchmarks/rsi_phase_headroom.py",
                                       "benchmarks/rsi_variable_phase_headroom.py"),
    "variable-phase-headroom-scheduling": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                            "engine/git_access.py", "benchmarks/rsi_phase_headroom.py"),
    "phase-aware-headroom-scheduling": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                        "engine/git_access.py"),
    "bound-aligned-peak-overlays": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py"),
    "realtime-private-authorization-pool": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                            "engine/git_access.py"),
    "supabase-realtime-transport-discovery": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                              "engine/git_access.py"),
    "supabase-realtime-send-only-transport": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                              "engine/git_access.py", "benchmarks/supabase_realtime_local/publishers.mjs",
                                              "benchmarks/supabase_realtime_local/package-lock.json",
                                              "benchmarks/supabase_realtime_local/package.json"),
    "supabase-realtime-usage-rating": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                       "engine/git_access.py"),
    "supabase-realtime-packages": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                   "engine/git_access.py"),
    "cloudflare-kv-monthly-tariff": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py"),
    "cloudflare-kv-read-shapes": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                 "engine/git_access.py", "benchmarks/d1_local/package-lock.json",
                                 "benchmarks/d1_local/kv_read_run.mjs", "benchmarks/d1_local/kv_read_worker.mjs",
                                 "benchmarks/d1_local/package.json", "benchmarks/local_miniflare.py"),
    "wrangler-kv-binding-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py"),
    "cloudflare-kv-list-metadata": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                   "engine/git_access.py", "benchmarks/d1_local/package-lock.json",
                                   "benchmarks/d1_local/kv_list_run.mjs", "benchmarks/d1_local/kv_list_worker.mjs",
                                   "benchmarks/d1_local/package.json", "benchmarks/local_miniflare.py"),
    "ci-tip-checkout-depth": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                              "engine/git_access.py"),
    "ci-full-history-partial-checkout": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py",
                                         "benchmarks/rsi_ci_checkout_depth.py"),
    "next-static-route-catalog": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                  "engine/git_access.py", "benchmarks/next_build_local/routes.mjs",
                                  "benchmarks/next_build_local/package-lock.json", "benchmarks/next_build_local/package.json"),
    "next-static-build-fetch-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "build-publication-transfer-encoding": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                            "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "route-publication-quality-gate": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "next-publication-preflight": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py", "benchmarks/next_build_local/package-lock.json",
                                    "benchmarks/next_build_local/package.json"),
    "shard-manifest-revalidation": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                     "engine/git_access.py", "benchmarks/rsi_publication_transfer_encoding.py"),
    "shard-manifest-http-transport": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                      "engine/git_access.py", "benchmarks/shard_transport.mjs"),
    "shard-manifest-delta": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                            "engine/git_access.py"),
    "daily-quota-window-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                  "engine/git_access.py"),
    "daily-quota-unavoidable-operations": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py",
                                           "benchmarks/rsi_daily_quota_windows.py"),
    "tanstack-visibility-freshness-tradeoffs": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                               "engine/git_access.py", "benchmarks/tanstack_local/focus_refresh.mjs",
                                               "benchmarks/tanstack_local/package-lock.json", "benchmarks/tanstack_local/package.json"),
    "tanstack-background-polling-signal": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                          "engine/git_access.py"),
    "tanstack-shared-polling-wire-savings": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                            "engine/git_access.py", "benchmarks/tanstack_local/polling.mjs",
                                            "benchmarks/tanstack_local/package-lock.json", "benchmarks/tanstack_local/package.json"),
    "skip-exact-settlement-cycle-reads": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                         "engine/git_access.py", "benchmarks/rsi_unchanged_cycle_writes.py",
                                         "benchmarks/rsi_batch_history.py", "benchmarks/rsi_supabase_exact_count.py",
                                         "benchmarks/rsi_supabase_default_select.py"),
    "skip-unchanged-cycle-writes": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py", "benchmarks/rsi_batch_history.py",
                                    "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py"),
    "route-lesson-coverage-packing": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                      "engine/git_access.py"),
    "bill-change-attribution": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                               "engine/git_access.py"),
    "aligned-usage-replay": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                             "engine/git_access.py"),
    "node-invariant-import-conditions": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                         "engine/git_access.py", "benchmarks/rsi_node_provider_aliases.py",
                                         "benchmarks/rsi_node_package_imports.py", "benchmarks/rsi_node_import_patterns.py"),
    "node-provider-package-aliases": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                      "engine/git_access.py", "benchmarks/rsi_node_import_patterns.py",
                                      "benchmarks/rsi_node_package_imports.py"),
    "node-local-package-import-patterns": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                           "engine/git_access.py", "benchmarks/rsi_node_package_imports.py"),
    "node-exact-local-package-imports": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                        "engine/git_access.py"),
    "hash-prefixed-typescript-aliases": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                        "engine/git_access.py"),
    "bounded-alias-prefix-screen": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py", "benchmarks/rsi_import_resolution_reuse.py"),
    "durable-object-rpc-session-shapes": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                         "engine/git_access.py", "benchmarks/d1_local/package-lock.json",
                                         "benchmarks/local_miniflare.py", "benchmarks/durable_local/rpc_run.mjs",
                                         "benchmarks/durable_local/rpc_fixture.mjs"),
    "durable-object-analytics-estimates": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                           "engine/git_access.py"),
    "scoped-durable-gate-guidance": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py", "benchmarks/durable_local/routing_fixture.mjs"),
    "durable-object-external-gate-signal": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                           "engine/git_access.py", "benchmarks/durable_local/routing_fixture.mjs"),
    "durable-object-independent-routing": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py",
                                           "benchmarks/d1_local/package-lock.json", "benchmarks/local_miniflare.py",
                                           "benchmarks/durable_local/routing_run.mjs",
                                           "benchmarks/durable_local/routing_fixture.mjs"),
    "durable-object-placement-search": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                        "engine/git_access.py", "engine/durable_duration.py",
                                        "benchmarks/rsi_durable_placement.py", "benchmarks/rsi_durable_isolate_layout.py",
                                        "benchmarks/fixtures/durable_isolates.py",
                                        "benchmarks/fixtures/durable_placement.py"),
    "durable-object-isolate-layout-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                            "benchmarks/frozen_checked.py", "engine/git_access.py",
                                            "engine/durable_duration.py", "benchmarks/rsi_durable_placement.py"),
    "durable-object-io-placement": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py", "engine/durable_duration.py"),
    "wrangler-durable-object-export-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                                "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "durable-object-cursor-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                       "engine/git_access.py", "rsi/evidence/durable-object-bounded-cursor.json"),
    "durable-object-bounded-cursor": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                     "engine/git_access.py", "benchmarks/d1_local/package-lock.json",
                                     "benchmarks/local_miniflare.py", "benchmarks/durable_local/cursor_run.mjs",
                                     "benchmarks/durable_local/cursor_fixture.mjs"),
    "bounded-import-resolution-reuse": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                        "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "single-read-project-aliases": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py"),
    "durable-object-alarm-memo": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                  "benchmarks/frozen_checked.py", "engine/git_access.py",
                                  "benchmarks/d1_local/package-lock.json", "benchmarks/rsi_durable_alarm.py",
                                  "benchmarks/durable_local/alarm_fixture.mjs", "benchmarks/durable_local/alarm_candidate.mjs",
                                  "benchmarks/durable_local/alarm_memo_fixture.mjs", "benchmarks/durable_local/alarm_memo_run.mjs"),
    "durable-object-alarm-write-dedup": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py",
                                         "benchmarks/d1_local/package-lock.json", "benchmarks/durable_local/alarm_fixture.mjs",
                                         "benchmarks/durable_local/alarm_run.mjs"),
    "durable-object-rated-requests": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "wrangler-durable-object-binding-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                                 "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "durable-object-paired-duration-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                              "engine/git_access.py", "benchmarks/rsi_durable_duration.py"),
    "durable-object-duration-replay": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                       "engine/git_access.py"),
    "durable-object-compute-tariff": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                     "engine/git_access.py"),
    "support-larger-legacy-lesson-snapshots": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                             "benchmarks/frozen_checked.py", "engine/git_access.py",
                                             "benchmarks/rsi_archived_lesson_search.py", "benchmarks/rsi_historical_lookup.py"),
    "bounded-archived-lesson-search": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                       "engine/git_access.py", "benchmarks/rsi_historical_lookup.py"),
    "model-reference-progressive-paths": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                          "engine/git_access.py", "benchmarks/rsi_provider_reference_paths.py"),
    "reuse-unchanged-ledger-retry-hints": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                          "engine/git_access.py", "benchmarks/rsi_governor_pacing_reuse.py"),
    "reuse-governor-pacing-limits": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                     "engine/git_access.py"),
    "reuse-rounded-pricing-curves": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                     "engine/git_access.py", "benchmarks/rsi_affine_bill_crossover.py",
                                     "benchmarks/rsi_rounded_crossover_bounds.py",
                                     "benchmarks/rsi_rounded_crossover_segments.py",
                                     "benchmarks/fixtures/rounded_crossover_bounds.py"),
    "price-rounded-workload-axis": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "rounded-crossover-boundary-refinement": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                               "benchmarks/frozen_checked.py", "engine/git_access.py",
                                               "benchmarks/rsi_affine_bill_crossover.py",
                                               "benchmarks/rsi_rounded_crossover_bounds.py",
                                               "benchmarks/fixtures/rounded_crossover_bounds.py"),
    "rounded-demand-crossover-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                        "engine/git_access.py", "benchmarks/rsi_affine_bill_crossover.py"),
    "constant-cost-workload-axis": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "price-joint-workload-axis": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                  "engine/git_access.py", "examples/d1-index-sweep/full.json",
                                  "examples/d1-index-sweep/partial.json", "examples/d1-index-sweep/shared-usage.json"),
    "joint-affine-account-curves": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                     "engine/git_access.py", "benchmarks/rsi_affine_bill_crossover.py",
                                     "rsi/evidence/d1-partial-index-tradeoff.json"),
    "derive-exact-affine-workload-axis": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                          "engine/git_access.py", "examples/d1-index-sweep/full.json",
                                          "examples/d1-index-sweep/partial.json", "examples/d1-index-sweep/shared-usage.json",
                                          "examples/d1-index-sweep/exact.json"),
    "priced-meter-demand-ranges": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                    "engine/git_access.py", "rsi/evidence/d1-partial-index-tradeoff.json"),
    "affine-bill-crossover": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                              "engine/git_access.py", "rsi/evidence/d1-partial-index-tradeoff.json"),
    "reuse-first-matched-sweep-sample": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                        "engine/git_access.py", "benchmarks/rsi_matched_demand_sweep.py",
                                        "rsi/evidence/d1-partial-index-tradeoff.json"),
    "matched-demand-cost-sweep": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                  "engine/git_access.py", "rsi/evidence/d1-partial-index-tradeoff.json"),
    "d1-partial-index-tradeoff": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/frozen_checked.py", "engine/git_access.py",
                                   "benchmarks/d1_local/package.json", "benchmarks/d1_local/package-lock.json",
                                   "benchmarks/d1_local/run.mjs", "benchmarks/d1_local/fixture.mjs"),
    "wrangler-d1-binding-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "d1-storage-database-tariff": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "d1-query-row-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                              "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "defer-audit-history-until-valid-report": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                              "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "shared-verified-worktree-pin-reads": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "conserved-outcome-ratio-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "bounded-positive-denominator-policy": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                             "engine/git_access.py", "benchmarks/rsi_bounded_unit_policy.py"),
    "bounded-measured-unit-policy": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "cumulative-outcome-counter-import": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "cumulative-outcome-telemetry": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "r2-response-failure-handoff": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/frozen_checked.py", "engine/git_access.py", "benchmarks/rsi_r2_access_log.py"),
    "r2-hidden-failure-charge-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "r2-partial-data-access-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/frozen_checked.py", "engine/git_access.py", "examples/r2-actions.json"),
    "cloudflare-r2-boto3-endpoint-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                             "benchmarks/frozen_checked.py", "engine/git_access.py",
                                             "benchmarks/rsi_r2_sdk_endpoint.py"),
    "cloudflare-r2-sdk-endpoint-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "provider-reference-progressive-paths": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                             "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "compact-context-cli-json": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                 "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "token-usage-partition-handoff": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "reviewed-usage-partition-quotes": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                        "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "conserved-linear-usage-charges": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "bounded-exact-queue-search": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/frozen_checked.py", "engine/git_access.py", "benchmarks/rsi_scheduler.py"),
    "next-image-import-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "prepared-robust-reading-plan": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py",
                                     "benchmarks/rsi_robust_reading_order.py",
                                     "benchmarks/rsi_budget_reading_value.py", "benchmarks/rsi_bounded_usage_quotes.py"),
    "robust-budget-reading-order": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py",
                                     "benchmarks/rsi_budget_reading_value.py", "benchmarks/rsi_bounded_usage_quotes.py"),
    "budget-reading-value-order": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/frozen_checked.py", "engine/git_access.py",
                                   "benchmarks/rsi_bounded_usage_quotes.py"),
    "prepared-budget-reading-thresholds": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py",
                                           "benchmarks/fixtures/budget_observation_threshold.py",
                                           "benchmarks/rsi_budget_observation_threshold.py",
                                           "benchmarks/rsi_bounded_usage_quotes.py"),
    "budget-observation-threshold-search": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py",
                                          "benchmarks/rsi_bounded_usage_quotes.py"),
    "usage-bound-budget-cli-gate": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/frozen_checked.py", "engine/git_access.py",
                                    "benchmarks/rsi_bounded_usage_quotes.py"),
    "inactive-credit-pool-screening": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py",
                                      "benchmarks/rsi_interaction_screening.py"),
    "inactive-tariff-pair-pruning": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py",
                                     "benchmarks/rsi_interaction_screening.py"),
    "structural-financial-pair-screening": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "repeated-window-service-coverage": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "bounded-batch-service-coverage": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                        "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "monotone-usage-charge-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "bounded-worktree-pin-reads": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "single-read-pinned-protocol": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "unpriced-image-width-frontier": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py", "benchmarks/rsi_image_width_mix.py"),
    "matched-image-width-economics": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "vercel-flat-cdn-capacity": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                 "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "drain-spool-file-footprint": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/frozen_checked.py", "engine/git_access.py",
                                   "benchmarks/fixtures/shared_drain_spool.py", "benchmarks/rsi_shared_drain_spool.py"),
    "bounded-finding-topic-diversity": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                        "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "guided-vercel-image-context": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "vercel-image-declaration-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "vercel-image-observability-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "vercel-image-optimization-tariff": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "shared-drain-spool-retention": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "constrained-queue-pace-selection": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py",
                                         "benchmarks/fixtures/empty_queue_pacing.py"),
    "bounded-empty-queue-polling": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "bounded-serialized-lesson-context": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "site-relevant-price-provenance": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "cloudflare-queue-action-attribution": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                            "benchmarks/frozen_checked.py", "engine/git_access.py",
                                            "benchmarks/rsi_queue_analytics_import.py"),
    "cloudflare-queue-analytics-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "wrangler-queue-declaration-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                            "benchmarks/frozen_checked.py", "engine/git_access.py",
                                            "benchmarks/rsi_metered_lesson_scope.py",
                                            "benchmarks/rsi_wrangler_observability.py"),
    "guided-metered-product-lesson-scope": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                            "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "supabase-drain-fanout-total-cost": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "supabase-drain-packaged-cost": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "queue-pointer-lifetime-contract": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "queue-payload-reference-total-cost": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "queue-durable-per-message-ack": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "queue-per-message-chunk-accounting": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "cloudflare-queues-monthly-pricing": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "measured-telemetry-quality-policy": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py",
                                          "benchmarks/rsi_outcome_telemetry.py",
                                          "benchmarks/fixtures/outcome_telemetry.py"),
    "bounded-telemetry-snapshot-buffer": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "outcome-aware-optional-telemetry": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "wrangler-observability-declaration-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                                    "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "observability-retention-peak-replay": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                            "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "cloudflare-observability-byte-pricing": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                              "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "bounded-historical-rsi-lookup": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "decision-aware-billing-block-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                              "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "reviewed-shared-meter-ranges": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/frozen_checked.py", "engine/git_access.py",
                                    "benchmarks/rsi_shared_unknown_delta.py",
                                    "benchmarks/rsi_unknown_meter_position.py"),
    "unknown-shared-meter-position": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py",
                                      "benchmarks/rsi_shared_unknown_delta.py"),
    "conditional-shared-usage-delta": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "r2-class-switch-shared-usage": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "r2-infrequent-object-residency": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "r2-storage-daily-peak-accounting": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "monotonic-model-transport-deadline": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py",
                                           "benchmarks/fixtures/model_attempt_cap.py",
                                           "benchmarks/fixtures/model_operation_deadline.py",
                                           "benchmarks/rsi_model_operation_deadline.py"),
    "async-model-operation-deadline": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/frozen_checked.py", "engine/git_access.py",
                                       "benchmarks/fixtures/model_attempt_cap.py"),
    "close-inherited-model-attempt-scope": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "async-model-transport-attempt-boundary": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                              "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "model-retry-outer-provider-signals": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "python-nested-model-retry-signal": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                        "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "nested-model-retry-clamp": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "rounded-forecast-billing-precision": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "decision-led-joint-credit-refinement": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                             "benchmarks/frozen_checked.py", "engine/git_access.py",
                                             "benchmarks/fixtures/joint_credit_envelope.py",
                                             "benchmarks/fixtures/joint_credit_frontier.py",
                                             "benchmarks/rsi_joint_credit_frontier.py",
                                             "benchmarks/rsi_joint_marginal_credit.py"),
    "bounded-joint-credit-frontier": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/frozen_checked.py",
                                     "engine/git_access.py", "benchmarks/fixtures/joint_credit_envelope.py",
                                     "benchmarks/rsi_joint_marginal_credit.py"),
    "joint-increment-shared-credit": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/frozen_checked.py", "engine/git_access.py"),
    "checked-frozen-worktrees": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "short-recording-critical-section": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "position-aware-marginal-credit-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                              "benchmarks/rsi_marginal_meter_price.py"),
    "rounded-marginal-meter-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/rsi_marginal_meter_price.py"),
    "continuous-marginal-meter-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "bounded-cache-probe-exploration": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/fixtures/cache_version_refresh.py",
                                       "benchmarks/rsi_cache_version_refresh.py"),
    "bounded-cache-version-refresh": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "replay-fingerprint-export-continuity": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "measured-workload-fingerprint-gate": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "ambleout-classified-replay-coverage": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/fixtures/ambleout/replay.json"),
    "r2-conditional-publish-attempt-cost": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/fixtures/concurrent_revision.py"),
    "r2-list-index-demand-warmup": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/rsi_r2_listing_economics.py",
                                    "benchmarks/fixtures/r2_listing_index.py"),
    "r2-versioned-list-index-economics": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "r2-action-analytics-import": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "wrangler-r2-declaration-discovery": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "cloudflare-r2-rounded-catalog": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/rsi_billing_increments.py"),
    "rounded-monthly-billable-quantities": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "postgres-self-time-meter-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/rsi_postgres_function_evidence.py",
                                          "benchmarks/rsi_postgres_inclusive_time.py",
                                          "benchmarks/rsi_policy_invocations.py",
                                          "benchmarks/fixtures/policy_invocations.py",
                                          "benchmarks/rsi_supabase_exact_count.py",
                                          "benchmarks/rsi_supabase_default_select.py"),
    "postgres-inclusive-function-time-additivity": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                                    "benchmarks/rsi_supabase_exact_count.py",
                                                    "benchmarks/rsi_supabase_default_select.py"),
    "postgres-transaction-helper-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                             "benchmarks/rsi_policy_invocations.py",
                                             "benchmarks/fixtures/policy_invocations.py",
                                             "benchmarks/rsi_supabase_exact_count.py",
                                             "benchmarks/rsi_supabase_default_select.py"),
    "rls-statement-invariant-helper-work": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/rsi_supabase_exact_count.py",
                                          "benchmarks/rsi_supabase_default_select.py"),
    "versioned-compression-verdict-reuse": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/rsi_prefix_compression.py"),
    "prefix-only-compression-transfer": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "bounded-audit-history-frontier": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "offline-discovery-git-diff": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                  "benchmarks/rsi_local_audit_git.py"),
    "offline-audit-git-object-access": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "audit-shared-pinned-blobs": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "worker-local-http-validator": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/rsi_http_validator_replay.py"),
    "offline-http-validator-replay": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "rsi/evidence/bounded-first-read-http-validator.json"),
    "bounded-first-read-http-validator": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/fixtures/conditional_payload.py",
                                          "benchmarks/rsi_conditional_payload.py"),
    "conditional-payload-work-transfer": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "combined-response-token-residual": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "partial-token-quota-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "direct-responses-cache-meter-import": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                            "benchmarks/rsi_messages_token_import.py"),
    "direct-messages-cache-meter-import": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "async-worker-failure-contract-transfer": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                              "benchmarks/rsi_bounded_async_tasks.py"),
    "asyncio-eager-comprehension-signal": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "bounded-async-task-footprint": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "minimum-batch-wait-cap": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/rsi_deadline_batches.py"),
    "deadline-aware-ledger-batch-replay": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "batched-ledger-lifecycle-overhead": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/rsi_batch_history.py", "benchmarks/rsi_supabase_exact_count.py",
                                         "benchmarks/rsi_supabase_default_select.py"),
    "grouped-admission-reservation-writes": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                             "benchmarks/rsi_batch_history.py", "benchmarks/rsi_supabase_exact_count.py",
                                             "benchmarks/rsi_supabase_default_select.py"),
    "grouped-settlement-receipt-writes": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/rsi_batch_receipt_lookup.py", "benchmarks/rsi_batch_history.py",
                                          "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py"),
    "batched-settlement-receipt-lookup": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/rsi_batch_history.py", "benchmarks/rsi_supabase_exact_count.py",
                                         "benchmarks/rsi_supabase_default_select.py"),
    "batched-admission-history-lookup": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                          "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py"),
    "decision-first-usage-collection": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                        "benchmarks/rsi_identifying_meter_windows.py",
                                        "benchmarks/rsi_meter_window_bounds.py", "benchmarks/rsi_surrounding_meter_windows.py"),
    "least-effort-meter-measurement-plan": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/rsi_identifying_meter_windows.py",
                                           "benchmarks/rsi_meter_window_bounds.py", "benchmarks/rsi_surrounding_meter_windows.py"),
    "identifying-meter-export-window": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                        "benchmarks/rsi_meter_window_bounds.py", "benchmarks/rsi_surrounding_meter_windows.py"),
    "reconciled-usage-policy-export": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/rsi_meter_window_bounds.py", "benchmarks/rsi_surrounding_meter_windows.py"),
    "bounded-physical-usage-gates": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "surrounding-window-meter-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/rsi_meter_window_bounds.py"),
    "disjoint-window-solver-bypass": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/rsi_meter_window_bounds.py"),
    "overlapping-meter-window-bounds": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "trace-specific-lesson-eligibility": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/rsi_route_memory.py", "benchmarks/rsi_batch_trace.py"),
    "route-balanced-lesson-retrieval": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/rsi_batch_trace.py"),
    "postgres-plan-write-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                    "benchmarks/rsi_postgres_index_write_cost.py",
                                    "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py"),
    "postgres-read-only-index-benefit": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py"),
    "postgres-plan-policy-proxies": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                     "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py"),
    "postgres-execution-plan-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                         "benchmarks/rsi_supabase_exact_count.py", "benchmarks/rsi_supabase_default_select.py"),
    "supabase-exact-count-cost-signal": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                        "benchmarks/rsi_supabase_default_select.py"),
    "supabase-embedded-wildcard-projection": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                             "benchmarks/rsi_supabase_default_select.py"),
    "supabase-head-projection-parity": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/rsi_supabase_default_select.py"),
    "supabase-implicit-column-projection": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "reuse-identical-forecast-quotes": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "conditional-reporting-gap-headroom": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                           "benchmarks/rsi_priced_headroom.py", "benchmarks/rsi_unreported_headroom.py"),
    "reporting-gap-high-band-transfer": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "priced-reporting-gap-headroom": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/rsi_unreported_headroom.py"),
    "unreported-allowance-headroom": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "external-checkpoint-read-hint": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                      "benchmarks/rsi_external_checkpoint.py"),
    "repeat-external-budget-checkpoint": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "javascript-marker-free-files": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/rsi_js_scan_anchors.py"),
    "javascript-negative-source-fast-path": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "javascript-timer-callback-scope": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "scenario-regret-dependence": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                   "benchmarks/rsi_scenario_regret.py"),
    "scenario-regret-frontier": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "transferable-cache-scope-allocation": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "partitioned-cache-scope-replay": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "bounded-multi-order-scheduling": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                       "benchmarks/rsi_scheduler.py"),
    "ignore-infeasible-scheduling-options": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                            "benchmarks/rsi_scheduler.py"),
    "incomplete-candidate-evidence": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "paired-net-value-scenarios": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "cache-retention-cost-inversion": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "timed-cache-residency-accounting": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "reuse-full-footprint-cache-capacities": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "cache-absolute-age-cap": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "cache-idle-expiry-replay": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "prompt-shortening-under-cache-threshold": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "reconcile-ai-token-meters": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "weighted-cache-object-admission": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "byte-capacity-cache-replay": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "measured-workload-partition-gate": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "transferable-coalescing-wait": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/rsi_coalescing_wait.py"),
    "instance-local-coalescing": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                  "benchmarks/rsi_coalescing_replay.py", "benchmarks/rsi_coalescing_selection.py",
                                  "benchmarks/rsi_coalescing_wait.py"),
    "coalescing-latency-constrained-selection": ("benchmarks/frozen.py", "engine/git_evidence.py",
                                                "benchmarks/rsi_coalescing_wait.py"),
    "paired-baseline-provenance": ("benchmarks/frozen.py", "engine/git_evidence.py"),
    "unused-loop-closure-signal": ("benchmarks/frozen.py", "engine/git_evidence.py", "benchmarks/rsi_js_iteration.py"),
    "javascript-unbraced-loop-work": ("benchmarks/rsi_js_iteration.py",),
    "ambleout-archived-routes": ("benchmarks/fixtures/ambleout/vercel.json",
                                 "benchmarks/fixtures/ambleout/vercel-routes.json"),
}
SUITES = {
    "forecast-and-peak-reference-context": ("rsi/forecast-capacity-context-protocol-v1.json",
                                            "benchmarks/rsi_forecast_capacity_context.py"),
    "serial-worker-headroom-scheduling": ("rsi/serial-worker-headroom-protocol-v1.json",
                                           "benchmarks/rsi_serial_worker_headroom.py"),
    "reuse-shared-headroom-profile": ("rsi/shared-headroom-profile-protocol-v1.json",
                                      "benchmarks/rsi_prepare_schedule_profile.py"),
    "joint-phase-headroom-scenarios": ("rsi/joint-phase-headroom-protocol-v1.json",
                                       "benchmarks/rsi_joint_phase_scenarios.py"),
    "variable-phase-headroom-scheduling": ("rsi/variable-phase-headroom-protocol-v1.json",
                                            "benchmarks/rsi_variable_phase_headroom.py"),
    "phase-aware-headroom-scheduling": ("rsi/phase-headroom-protocol-v1.json",
                                        "benchmarks/rsi_phase_headroom.py"),
    "bound-aligned-peak-overlays": ("rsi/peak-overlay-protocol-v1.json",
                                    "benchmarks/rsi_aligned_peak_overlay.py"),
    "realtime-private-authorization-pool": ("rsi/private-publisher-pool-protocol-v1.json",
                                            "benchmarks/rsi_private_publisher_pool.py"),
    "supabase-realtime-transport-discovery": ("rsi/supabase-realtime-discovery-protocol-v1.json",
                                              "benchmarks/rsi_supabase_realtime_discovery.py"),
    "supabase-realtime-send-only-transport": ("rsi/supabase-send-only-protocol-v1.json",
                                              "benchmarks/rsi_supabase_send_only.py"),
    "supabase-realtime-usage-rating": ("rsi/supabase-realtime-rating-protocol-v1.json",
                                       "benchmarks/rsi_supabase_realtime_rating.py"),
    "supabase-realtime-packages": ("rsi/supabase-realtime-tariff-protocol-v1.json",
                                   "benchmarks/rsi_supabase_realtime_tariff.py"),
    "cloudflare-kv-monthly-tariff": ("rsi/cloudflare-kv-tariff-protocol-v1.json",
                                    "benchmarks/rsi_cloudflare_kv_tariff.py"),
    "cloudflare-kv-read-shapes": ("rsi/cloudflare-kv-read-shapes-protocol-v1.json",
                                 "benchmarks/rsi_cloudflare_kv_read_shapes.py"),
    "wrangler-kv-binding-evidence": ("rsi/cloudflare-kv-binding-protocol-v1.json",
                                    "benchmarks/rsi_cloudflare_kv_binding.py"),
    "cloudflare-kv-list-metadata": ("rsi/cloudflare-kv-list-metadata-protocol-v1.json",
                                   "benchmarks/rsi_cloudflare_kv_list_metadata.py"),
    "ci-tip-checkout-depth": ("rsi/ci-checkout-depth-protocol-v1.json", "benchmarks/rsi_ci_checkout_depth.py"),
    "ci-full-history-partial-checkout": ("rsi/ci-partial-checkout-protocol-v1.json",
                                         "benchmarks/rsi_ci_partial_checkout.py"),
    "next-static-route-catalog": ("rsi/next-build-routes-protocol-v1.json", "benchmarks/rsi_next_build_routes.py"),
    "next-static-build-fetch-evidence": ("rsi/next-build-fetch-protocol-v1.json",
                                         "benchmarks/rsi_next_build_fetch_signal.py"),
    "build-publication-transfer-encoding": ("rsi/publication-transfer-encoding-protocol-v1.json",
                                            "benchmarks/rsi_publication_transfer_encoding.py"),
    "route-publication-quality-gate": ("rsi/route-publication-gate-protocol-v1.json",
                                       "benchmarks/rsi_route_publication_gate.py"),
    "next-publication-preflight": ("rsi/next-publication-preflight-protocol-v1.json",
                                    "benchmarks/rsi_next_publication_preflight.py"),
    "shard-manifest-revalidation": ("rsi/shard-manifest-protocol-v1.json",
                                     "benchmarks/rsi_shard_manifest_revalidation.py"),
    "shard-manifest-http-transport": ("rsi/shard-transport-protocol-v1.json", "benchmarks/rsi_shard_transport.py"),
    "shard-manifest-delta": ("rsi/shard-manifest-delta-protocol-v1.json", "benchmarks/rsi_shard_manifest_delta.py"),
    "daily-quota-window-bounds": ("rsi/daily-quota-windows-protocol-v1.json", "benchmarks/rsi_daily_quota_windows.py"),
    "daily-quota-unavoidable-operations": ("rsi/daily-quota-unplaced-protocol-v1.json",
                                           "benchmarks/rsi_daily_quota_unplaced.py"),
    "tanstack-visibility-freshness-tradeoffs": ("rsi/tanstack-visibility-protocol-v1.json",
                                               "benchmarks/rsi_tanstack_visibility.py"),
    "tanstack-background-polling-signal": ("rsi/tanstack-background-detection-protocol-v1.json",
                                          "benchmarks/rsi_tanstack_background_detection.py"),
    "tanstack-shared-polling-wire-savings": ("rsi/tanstack-shared-polling-protocol-v1.json",
                                            "benchmarks/rsi_tanstack_shared_polling.py"),
    "skip-exact-settlement-cycle-reads": ("rsi/exact-settlement-reads-protocol-v1.json",
                                         "benchmarks/rsi_exact_settlement_reads.py"),
    "skip-unchanged-cycle-writes": ("rsi/unchanged-cycle-writes-protocol-v1.json",
                                    "benchmarks/rsi_unchanged_cycle_writes.py"),
    "route-lesson-coverage-packing": ("rsi/route-context-allocation-protocol-v1.json",
                                      "benchmarks/rsi_route_context_allocation.py"),
    "bill-change-attribution": ("rsi/bill-change-protocol-v1.json", "benchmarks/rsi_bill_change.py"),
    "aligned-usage-replay": ("rsi/aligned-usage-replay-protocol-v1.json", "benchmarks/rsi_aligned_usage_replay.py"),
    "durable-object-paired-duration-bounds": ("rsi/durable-paired-duration-protocol-v1.json",
                                              "benchmarks/rsi_durable_paired_duration.py"),
    "durable-object-duration-replay": ("rsi/durable-duration-protocol-v1.json", "benchmarks/rsi_durable_duration.py"),
    "durable-object-rated-requests": ("rsi/durable-requests-protocol-v1.json", "benchmarks/rsi_durable_requests.py"),
    "durable-object-alarm-write-dedup": ("rsi/durable-alarm-protocol-v1.json", "benchmarks/rsi_durable_alarm.py"),
    "durable-object-alarm-memo": ("rsi/durable-alarm-memo-protocol-v1.json", "benchmarks/rsi_durable_alarm_memo.py"),
    "single-read-project-aliases": ("rsi/tsconfig-reads-protocol-v1.json", "benchmarks/rsi_tsconfig_reads.py"),
    "bounded-import-resolution-reuse": ("rsi/import-resolution-reuse-protocol-v1.json",
                                        "benchmarks/rsi_import_resolution_reuse.py"),
    "durable-object-bounded-cursor": ("rsi/durable-cursor-protocol-v1.json", "benchmarks/rsi_durable_cursor.py"),
    "durable-object-cursor-evidence": ("rsi/durable-cursor-evidence-protocol-v1.json",
                                       "benchmarks/rsi_durable_cursor_evidence.py"),
    "wrangler-durable-object-export-evidence": ("rsi/durable-export-protocol-v1.json", "benchmarks/rsi_durable_exports.py"),
    "durable-object-io-placement": ("rsi/durable-placement-protocol-v1.json", "benchmarks/rsi_durable_placement.py"),
    "durable-object-isolate-layout-bounds": ("rsi/durable-isolate-layout-protocol-v1.json",
                                            "benchmarks/rsi_durable_isolate_layout.py"),
    "durable-object-placement-search": ("rsi/durable-placement-search-protocol-v1.json",
                                         "benchmarks/rsi_durable_placement_search.py"),
    "durable-object-independent-routing": ("rsi/durable-independent-routing-protocol-v1.json",
                                           "benchmarks/rsi_durable_independent_routing.py"),
    "durable-object-external-gate-signal": ("rsi/durable-external-gate-protocol-v1.json",
                                           "benchmarks/rsi_durable_external_gate.py"),
    "scoped-durable-gate-guidance": ("rsi/durable-gate-guidance-protocol-v1.json", "benchmarks/rsi_durable_gate_guidance.py"),
    "durable-object-analytics-estimates": ("rsi/durable-analytics-protocol-v1.json", "benchmarks/rsi_durable_analytics.py"),
    "durable-object-rpc-session-shapes": ("rsi/durable-rpc-sessions-protocol-v1.json",
                                         "benchmarks/rsi_durable_rpc_sessions.py"),
    "bounded-alias-prefix-screen": ("rsi/alias-prefix-screen-protocol-v1.json", "benchmarks/rsi_alias_prefix_screen.py"),
    "hash-prefixed-typescript-aliases": ("rsi/hash-path-alias-protocol-v1.json", "benchmarks/rsi_hash_path_alias.py"),
    "node-exact-local-package-imports": ("rsi/node-package-imports-protocol-v1.json", "benchmarks/rsi_node_package_imports.py"),
    "node-local-package-import-patterns": ("rsi/node-import-patterns-protocol-v1.json", "benchmarks/rsi_node_import_patterns.py"),
    "node-provider-package-aliases": ("rsi/node-provider-aliases-protocol-v1.json", "benchmarks/rsi_node_provider_aliases.py"),
    "node-invariant-import-conditions": ("rsi/node-invariant-conditions-protocol-v1.json",
                                        "benchmarks/rsi_node_invariant_conditions.py"),
    "durable-object-compute-tariff": ("rsi/durable-object-compute-protocol-v1.json", "benchmarks/rsi_durable_object_tariff.py"),
    "support-larger-legacy-lesson-snapshots": ("rsi/legacy-lesson-snapshot-protocol-v1.json", "benchmarks/rsi_legacy_lesson_snapshots.py"),
    "bounded-archived-lesson-search": ("rsi/archived-lesson-search-protocol-v1.json", "benchmarks/rsi_archived_lesson_search.py"),
    "model-reference-progressive-paths": ("rsi/model-reference-path-protocol-v1.json", "benchmarks/rsi_model_reference_paths.py"),
    "reuse-unchanged-ledger-retry-hints": ("rsi/governor-retry-memo-protocol-v1.json", "benchmarks/rsi_governor_retry_memo.py"),
    "reuse-governor-pacing-limits": ("rsi/governor-pacing-reuse-protocol-v1.json", "benchmarks/rsi_governor_pacing_reuse.py"),
    "reuse-rounded-pricing-curves": ("rsi/rounded-curve-reuse-protocol-v1.json", "benchmarks/rsi_rounded_curve_reuse.py"),
    "price-rounded-workload-axis": ("rsi/rounded-workload-axis-protocol-v1.json", "benchmarks/rsi_rounded_workload_axis.py"),
    "rounded-crossover-boundary-refinement": ("rsi/rounded-crossover-segments-protocol-v1.json",
                                               "benchmarks/rsi_rounded_crossover_segments.py"),
    "rounded-demand-crossover-bounds": ("rsi/rounded-crossover-protocol-v1.json", "benchmarks/rsi_rounded_crossover_bounds.py"),
    "constant-cost-workload-axis": ("rsi/constant-cost-workload-axis-protocol-v1.json", "benchmarks/rsi_constant_cost_workload.py"),
    "price-joint-workload-axis": ("rsi/joint-workload-axis-protocol-v1.json", "benchmarks/rsi_joint_workload_axis.py"),
    "joint-affine-account-curves": ("rsi/joint-affine-curves-protocol-v1.json", "benchmarks/rsi_joint_affine_curves.py"),
    "derive-exact-affine-workload-axis": ("rsi/exact-workload-axis-protocol-v1.json", "benchmarks/rsi_exact_workload_axis.py"),
    "priced-meter-demand-ranges": ("rsi/meter-demand-price-protocol-v1.json", "benchmarks/rsi_meter_demand_prices.py"),
    "affine-bill-crossover": ("rsi/affine-bill-crossover-protocol-v1.json", "benchmarks/rsi_affine_bill_crossover.py"),
    "reuse-first-matched-sweep-sample": ("rsi/matched-sweep-compile-protocol-v1.json", "benchmarks/rsi_matched_sweep_compile.py"),
    "matched-demand-cost-sweep": ("rsi/matched-demand-sweep-protocol-v1.json", "benchmarks/rsi_matched_demand_sweep.py"),
    "d1-partial-index-tradeoff": ("rsi/d1-partial-index-protocol-v1.json", "benchmarks/rsi_d1_partial_index.py"),
    "wrangler-d1-binding-evidence": ("rsi/d1-binding-protocol-v1.json", "benchmarks/rsi_d1_binding.py"),
    "wrangler-durable-object-binding-evidence": ("rsi/durable-object-binding-protocol-v1.json",
                                                 "benchmarks/rsi_durable_binding.py"),
    "d1-storage-database-tariff": ("rsi/d1-storage-price-protocol-v1.json", "benchmarks/rsi_d1_storage_prices.py"),
    "d1-query-row-evidence": ("rsi/d1-row-metadata-protocol-v1.json", "benchmarks/rsi_d1_row_metadata.py"),
    "defer-audit-history-until-valid-report": ("rsi/lazy-audit-history-protocol-v1.json", "benchmarks/rsi_lazy_audit_history.py"),
    "shared-verified-worktree-pin-reads": ("rsi/audit-shared-worktree-protocol-v1.json",
                                          "benchmarks/rsi_audit_shared_worktree_reads.py"),
    "conserved-outcome-ratio-bounds": ("rsi/conserved-outcome-ratio-protocol-v1.json", "benchmarks/rsi_conserved_outcome_ratios.py"),
    "bounded-positive-denominator-policy": ("rsi/bounded-ratio-policy-protocol-v1.json", "benchmarks/rsi_bounded_ratio_policy.py"),
    "bounded-measured-unit-policy": ("rsi/bounded-unit-policy-protocol-v1.json", "benchmarks/rsi_bounded_unit_policy.py"),
    "cumulative-outcome-counter-import": ("rsi/outcome-counter-import-protocol-v1.json",
                                          "benchmarks/rsi_outcome_counter_import.py"),
    "cumulative-outcome-telemetry": ("rsi/cumulative-outcomes-protocol-v1.json", "benchmarks/rsi_cumulative_outcomes.py"),
    "r2-response-failure-handoff": ("rsi/r2-failure-handoff-protocol-v1.json", "benchmarks/rsi_r2_failure_handoff.py"),
    "r2-hidden-failure-charge-evidence": ("rsi/r2-hidden-failures-protocol-v1.json", "benchmarks/rsi_r2_hidden_failures.py"),
    "r2-partial-data-access-evidence": ("rsi/r2-data-access-protocol-v1.json", "benchmarks/rsi_r2_access_log.py"),
    "cloudflare-r2-boto3-endpoint-evidence": ("rsi/r2-boto3-endpoint-protocol-v1.json", "benchmarks/rsi_r2_boto3_endpoint.py"),
    "cloudflare-r2-sdk-endpoint-evidence": ("rsi/r2-sdk-endpoint-protocol-v1.json", "benchmarks/rsi_r2_sdk_endpoint.py"),
    "provider-reference-progressive-paths": ("rsi/provider-reference-path-protocol-v1.json",
                                             "benchmarks/rsi_provider_reference_paths.py"),
    "compact-context-cli-json": ("rsi/compact-context-cli-protocol-v1.json", "benchmarks/rsi_compact_tool_json.py"),
    "token-usage-partition-handoff": ("rsi/token-partition-protocol-v1.json", "benchmarks/rsi_token_partitions.py"),
    "reviewed-usage-partition-quotes": ("rsi/usage-partition-quote-protocol-v1.json", "benchmarks/rsi_usage_partitions.py"),
    "conserved-linear-usage-charges": ("rsi/conserved-usage-protocol-v1.json", "benchmarks/rsi_conserved_usage.py"),
    "bounded-exact-queue-search": ("rsi/short-plan-search-protocol-v1.json", "benchmarks/rsi_short_plan_search.py"),
    "next-image-import-evidence": ("rsi/next-image-import-protocol-v1.json", "benchmarks/rsi_next_image_imports.py"),
    "prepared-robust-reading-plan": ("rsi/prepared-reading-plan-protocol-v1.json", "benchmarks/rsi_prepared_reading_plan.py"),
    "robust-budget-reading-order": ("rsi/robust-reading-order-protocol-v1.json", "benchmarks/rsi_robust_reading_order.py"),
    "budget-reading-value-order": ("rsi/budget-reading-value-protocol-v1.json", "benchmarks/rsi_budget_reading_value.py"),
    "prepared-budget-reading-thresholds": ("rsi/prepared-budget-threshold-protocol-v1.json",
                                           "benchmarks/rsi_budget_threshold_preparation.py"),
    "budget-observation-threshold-search": ("rsi/budget-observation-threshold-protocol-v1.json",
                                          "benchmarks/rsi_budget_observation_threshold.py"),
    "usage-bound-budget-cli-gate": ("rsi/usage-budget-cli-gate-protocol-v1.json",
                                    "benchmarks/rsi_usage_budget_cli_gate.py"),
    "inactive-credit-pool-screening": ("rsi/inactive-credit-pool-protocol-v1.json", "benchmarks/rsi_inactive_shared_credit.py"),
    "inactive-tariff-pair-pruning": ("rsi/inactive-tariff-screen-protocol-v1.json", "benchmarks/rsi_inactive_tariff_screen.py"),
    "structural-financial-pair-screening": ("rsi/interaction-screening-protocol-v1.json",
                                           "benchmarks/rsi_interaction_screening.py"),
    "repeated-window-service-coverage": ("rsi/repeated-window-service-protocol-v1.json",
                                         "benchmarks/rsi_repeated_window_service.py"),
    "bounded-batch-service-coverage": ("rsi/batch-service-coverage-protocol-v1.json",
                                        "benchmarks/rsi_batch_service_coverage.py"),
    "monotone-usage-charge-bounds": ("rsi/bounded-usage-quotes-protocol-v1.json",
                                     "benchmarks/rsi_bounded_usage_quotes.py"),
    "bounded-worktree-pin-reads": ("rsi/bounded-worktree-pin-protocol-v1.json", "benchmarks/rsi_bounded_pin_reads.py"),
    "single-read-pinned-protocol": ("rsi/pinned-protocol-reads-v1.json", "benchmarks/rsi_pinned_protocol_reads.py"),
    "unpriced-image-width-frontier": ("rsi/image-width-frontier-protocol-v1.json", "benchmarks/rsi_image_width_frontier.py"),
    "matched-image-width-economics": ("rsi/image-width-mix-protocol-v1.json", "benchmarks/rsi_image_width_mix.py"),
    "vercel-flat-cdn-capacity": ("rsi/vercel-flat-cdn-protocol-v1.json", "benchmarks/rsi_vercel_flat_cdn.py"),
    "drain-spool-file-footprint": ("rsi/drain-spool-files-protocol-v1.json", "benchmarks/rsi_drain_spool_files.py"),
    "bounded-finding-topic-diversity": ("rsi/finding-topic-diversity-protocol-v1.json", "benchmarks/rsi_finding_topic_diversity.py"),
    "guided-vercel-image-context": ("rsi/vercel-image-context-protocol-v1.json", "benchmarks/rsi_vercel_image_context.py"),
    "vercel-image-declaration-evidence": ("rsi/vercel-image-discovery-protocol-v1.json",
                                          "benchmarks/rsi_vercel_image_discovery.py"),
    "vercel-image-observability-evidence": ("rsi/vercel-image-observability-protocol-v1.json",
                                           "benchmarks/rsi_vercel_image_observability.py"),
    "vercel-image-optimization-tariff": ("rsi/vercel-image-pricing-protocol-v1.json", "benchmarks/rsi_vercel_image_pricing.py"),
    "shared-drain-spool-retention": ("rsi/shared-drain-spool-protocol-v1.json", "benchmarks/rsi_shared_drain_spool.py"),
    "constrained-queue-pace-selection": ("rsi/queue-pace-selection-protocol-v1.json",
                                         "benchmarks/rsi_queue_pace_selection.py"),
    "bounded-empty-queue-polling": ("rsi/empty-queue-pacing-protocol-v1.json",
                                   "benchmarks/rsi_empty_queue_pacing.py"),
    "bounded-serialized-lesson-context": ("rsi/lesson-byte-budget-protocol-v1.json",
                                          "benchmarks/rsi_lesson_byte_budget.py"),
    "site-relevant-price-provenance": ("rsi/site-price-provenance-protocol-v1.json",
                                       "benchmarks/rsi_site_price_provenance.py"),
    "cloudflare-queue-action-attribution": ("rsi/queue-action-attribution-protocol-v1.json",
                                            "benchmarks/rsi_queue_action_attribution.py"),
    "cloudflare-queue-analytics-evidence": ("rsi/queue-analytics-import-protocol-v1.json",
                                           "benchmarks/rsi_queue_analytics_import.py"),
    "wrangler-queue-declaration-evidence": ("rsi/wrangler-queue-discovery-protocol-v1.json",
                                            "benchmarks/rsi_wrangler_queue_discovery.py"),
    "guided-metered-product-lesson-scope": ("rsi/metered-lesson-scope-protocol-v1.json",
                                            "benchmarks/rsi_metered_lesson_scope.py"),
    "supabase-drain-fanout-total-cost": ("rsi/supabase-drain-fanout-protocol-v1.json",
                                         "benchmarks/rsi_supabase_drain_fanout.py"),
    "supabase-drain-packaged-cost": ("rsi/supabase-log-drain-pricing-protocol-v1.json",
                                    "benchmarks/rsi_supabase_log_drain_pricing.py"),
    "queue-pointer-lifetime-contract": ("rsi/queue-pointer-contract-protocol-v1.json",
                                       "benchmarks/rsi_queue_pointer_contract.py"),
    "queue-payload-reference-total-cost": ("rsi/queue-pointer-economics-protocol-v1.json",
                                           "benchmarks/rsi_queue_pointer_economics.py"),
    "queue-durable-per-message-ack": ("rsi/queue-ack-isolation-protocol-v1.json",
                                     "benchmarks/rsi_queue_ack_isolation.py"),
    "queue-per-message-chunk-accounting": ("rsi/queue-message-chunks-protocol-v1.json",
                                           "benchmarks/rsi_queue_message_chunks.py"),
    "cloudflare-queues-monthly-pricing": ("rsi/cloudflare-queues-pricing-protocol-v1.json",
                                          "benchmarks/rsi_cloudflare_queues_pricing.py"),
    "measured-telemetry-quality-policy": ("rsi/telemetry-policy-gate-protocol-v1.json",
                                          "benchmarks/rsi_telemetry_policy_gate.py"),
    "bounded-telemetry-snapshot-buffer": ("rsi/telemetry-snapshot-protocol-v1.json",
                                          "benchmarks/rsi_telemetry_snapshot.py"),
    "outcome-aware-optional-telemetry": ("rsi/outcome-telemetry-protocol-v1.json",
                                         "benchmarks/rsi_outcome_telemetry.py"),
    "wrangler-observability-declaration-evidence": ("rsi/wrangler-observability-protocol-v1.json",
                                                    "benchmarks/rsi_wrangler_observability.py"),
    "observability-retention-peak-replay": ("rsi/observability-retention-protocol-v1.json",
                                            "benchmarks/rsi_observability_retention.py"),
    "cloudflare-observability-byte-pricing": ("rsi/cloudflare-observability-pricing-protocol-v1.json",
                                              "benchmarks/rsi_cloudflare_observability_pricing.py"),
    "bounded-historical-rsi-lookup": ("rsi/historical-lookup-protocol-v1.json",
                                    "benchmarks/rsi_historical_lookup.py"),
    "decision-aware-billing-block-evidence": ("rsi/block-decision-question-protocol-v1.json",
                                              "benchmarks/rsi_block_decision_question.py"),
    "reviewed-shared-meter-ranges": ("rsi/reviewed-meter-ranges-protocol-v1.json",
                                    "benchmarks/rsi_reviewed_meter_ranges.py"),
    "unknown-shared-meter-position": ("rsi/unknown-meter-position-protocol-v1.json",
                                      "benchmarks/rsi_unknown_meter_position.py"),
    "conditional-shared-usage-delta": ("rsi/shared-unknown-delta-protocol-v1.json",
                                       "benchmarks/rsi_shared_unknown_delta.py"),
    "r2-class-switch-shared-usage": ("rsi/r2-class-switch-protocol-v1.json",
                                     "benchmarks/rsi_r2_storage_class_switch.py"),
    "r2-infrequent-object-residency": ("rsi/r2-minimum-residency-protocol-v1.json",
                                      "benchmarks/rsi_r2_minimum_residency.py"),
    "r2-storage-daily-peak-accounting": ("rsi/r2-daily-storage-protocol-v1.json",
                                         "benchmarks/rsi_r2_daily_storage_peak.py"),
    "monotonic-model-transport-deadline": ("rsi/transport-deadline-protocol-v1.json",
                                           "benchmarks/rsi_transport_deadline.py"),
    "async-model-operation-deadline": ("rsi/model-deadline-protocol-v1.json",
                                       "benchmarks/rsi_model_operation_deadline.py"),
    "close-inherited-model-attempt-scope": ("rsi/attempt-scope-exit-protocol-v1.json",
                                           "benchmarks/rsi_async_attempt_scope_exit.py"),
    "async-model-transport-attempt-boundary": ("rsi/model-attempt-boundary-protocol-v1.json",
                                              "benchmarks/rsi_model_attempt_boundary.py"),
    "model-retry-outer-provider-signals": ("rsi/retry-outer-policy-protocol-v1.json",
                                          "benchmarks/rsi_retry_outer_policy.py"),
    "python-nested-model-retry-signal": ("rsi/nested-retry-signal-protocol-v1.json",
                                        "benchmarks/rsi_nested_retry_signal.py"),
    "nested-model-retry-clamp": ("rsi/model-retry-clamp-protocol-v1.json", "benchmarks/rsi_model_retry_clamp.py"),
    "rounded-forecast-billing-precision": ("rsi/rounded-forecast-protocol-v1.json",
                                          "benchmarks/rsi_rounded_forecast_precision.py"),
    "decision-led-joint-credit-refinement": ("rsi/contested-credit-protocol-v1.json",
                                             "benchmarks/rsi_contested_credit_decision.py"),
    "bounded-joint-credit-frontier": ("rsi/joint-credit-frontier-protocol-v1.json",
                                     "benchmarks/rsi_joint_credit_frontier.py"),
    "joint-increment-shared-credit": ("rsi/joint-credit-protocol-v1.json",
                                      "benchmarks/rsi_joint_marginal_credit.py"),
    "checked-frozen-worktrees": ("rsi/checked-worktree-protocol-v1.json",
                                 "benchmarks/rsi_checked_worktree.py"),
    "short-recording-critical-section": ("rsi/record-lock-duration-protocol-v1.json",
                                         "benchmarks/rsi_record_lock_duration.py"),
    "position-aware-marginal-credit-bounds": ("rsi/marginal-credit-protocol-v1.json",
                                              "benchmarks/rsi_marginal_credit_bounds.py"),
    "rounded-marginal-meter-bounds": ("rsi/rounded-marginal-protocol-v1.json",
                                     "benchmarks/rsi_rounded_marginal_price.py"),
    "continuous-marginal-meter-bounds": ("rsi/marginal-meter-protocol-v1.json",
                                        "benchmarks/rsi_marginal_meter_price.py"),
    "bounded-cache-probe-exploration": ("rsi/cache-probe-budget-protocol-v1.json",
                                        "benchmarks/rsi_cache_probe_budget.py"),
    "bounded-cache-version-refresh": ("rsi/cache-version-refresh-protocol-v1.json",
                                      "benchmarks/rsi_cache_version_refresh.py"),
    "replay-fingerprint-export-continuity": ("rsi/workload-digest-exports-protocol-v1.json",
                                            "benchmarks/rsi_workload_digest_exports.py"),
    "measured-workload-fingerprint-gate": ("rsi/workload-digest-protocol-v1.json",
                                          "benchmarks/rsi_workload_digest.py"),
    "direct-responses-cache-meter-import": ("rsi/responses-token-import-protocol-v1.json",
                                            "benchmarks/rsi_responses_token_import.py"),
    "direct-messages-cache-meter-import": ("rsi/messages-token-import-protocol-v1.json",
                                          "benchmarks/rsi_messages_token_import.py"),
    "async-worker-failure-contract-transfer": ("rsi/async-failure-contract-protocol-v1.json",
                                               "benchmarks/rsi_async_failure_contract.py"),
    "asyncio-eager-comprehension-signal": ("rsi/async-gather-signal-protocol-v1.json", "benchmarks/rsi_async_gather_signal.py"),
    "bounded-async-task-footprint": ("rsi/async-task-footprint-protocol-v1.json", "benchmarks/rsi_bounded_async_tasks.py"),
    "minimum-batch-wait-cap": ("rsi/batch-wait-cap-protocol-v1.json", "benchmarks/rsi_batch_wait_cap.py"),
    "deadline-aware-ledger-batch-replay": ("rsi/deadline-batch-protocol-v1.json", "benchmarks/rsi_deadline_batches.py"),
    "batched-ledger-lifecycle-overhead": ("rsi/ledger-lifecycle-protocol-v1.json", "benchmarks/rsi_ledger_lifecycle.py"),
    "grouped-admission-reservation-writes": ("rsi/grouped-reservation-writes-protocol-v1.json",
                                             "benchmarks/rsi_grouped_admission_writes.py"),
    "grouped-settlement-receipt-writes": ("rsi/grouped-receipt-writes-protocol-v1.json",
                                          "benchmarks/rsi_grouped_receipt_writes.py"),
    "batched-settlement-receipt-lookup": ("rsi/batch-receipt-lookup-protocol-v1.json", "benchmarks/rsi_batch_receipt_lookup.py"),
    "batched-admission-history-lookup": ("rsi/batch-history-protocol-v1.json", "benchmarks/rsi_batch_history.py"),
    "decision-first-usage-collection": ("rsi/decision-first-collection-protocol-v1.json",
                                        "benchmarks/rsi_decision_first_collection.py"),
    "least-effort-meter-measurement-plan": ("rsi/least-effort-meter-plan-protocol-v1.json",
                                           "benchmarks/rsi_least_effort_meter_plan.py"),
    "identifying-meter-export-window": ("rsi/identifying-meter-window-protocol-v1.json",
                                        "benchmarks/rsi_identifying_meter_windows.py"),
    "reconciled-usage-policy-export": ("rsi/reconciled-policy-export-protocol-v1.json",
                                       "benchmarks/rsi_reconciled_policy_export.py"),
    "bounded-physical-usage-gates": ("rsi/bounded-usage-policy-protocol-v1.json", "benchmarks/rsi_bounded_usage_policies.py"),
    "surrounding-window-meter-evidence": ("rsi/surrounding-window-protocol-v1.json",
                                         "benchmarks/rsi_surrounding_meter_windows.py"),
    "disjoint-window-solver-bypass": ("rsi/disjoint-window-speed-protocol-v1.json",
                                     "benchmarks/rsi_disjoint_window_speed.py"),
    "overlapping-meter-window-bounds": ("rsi/meter-window-bounds-protocol-v1.json", "benchmarks/rsi_meter_window_bounds.py"),
    "trace-specific-lesson-eligibility": ("rsi/trace-lesson-topics-protocol-v1.json", "benchmarks/rsi_trace_lesson_topics.py"),
    "route-balanced-lesson-retrieval": ("rsi/route-memory-protocol-v1.json", "benchmarks/rsi_route_memory.py"),
    "postgres-plan-write-evidence": ("rsi/postgres-plan-wal-protocol-v1.json", "benchmarks/rsi_postgres_plan_wal.py"),
    "postgres-read-only-index-benefit": ("rsi/postgres-index-write-cost-protocol-v1.json",
                                         "benchmarks/rsi_postgres_index_write_cost.py"),
    "postgres-plan-policy-proxies": ("rsi/postgres-plan-policy-protocol-v1.json", "benchmarks/rsi_postgres_plan_policy.py"),
    "postgres-execution-plan-evidence": ("rsi/postgres-plan-protocol-v1.json", "benchmarks/rsi_postgres_plan.py"),
    "supabase-exact-count-cost-signal": ("rsi/supabase-exact-count-protocol-v1.json",
                                        "benchmarks/rsi_supabase_exact_count.py"),
    "supabase-embedded-wildcard-projection": ("rsi/supabase-embedded-projection-protocol-v1.json",
                                             "benchmarks/rsi_supabase_embedded_projection.py"),
    "supabase-head-projection-parity": ("rsi/supabase-head-projection-protocol-v1.json",
                                       "benchmarks/rsi_supabase_head_projection.py"),
    "supabase-implicit-column-projection": ("rsi/supabase-default-select-protocol-v1.json",
                                           "benchmarks/rsi_supabase_default_select.py"),
    "reuse-identical-forecast-quotes": ("rsi/reuse-forecast-quotes-protocol-v1.json",
                                        "benchmarks/rsi_reuse_forecast_quotes.py"),
    "conditional-reporting-gap-headroom": ("rsi/conditional-headroom-protocol-v1.json",
                                           "benchmarks/rsi_conditional_headroom.py"),
    "reporting-gap-high-band-transfer": ("rsi/reporting-gap-transfer-protocol-v1.json",
                                         "benchmarks/rsi_reporting_gap_transfer.py"),
    "priced-reporting-gap-headroom": ("rsi/priced-headroom-protocol-v1.json", "benchmarks/rsi_priced_headroom.py"),
    "unreported-allowance-headroom": ("rsi/unreported-headroom-protocol-v1.json",
                                      "benchmarks/rsi_unreported_headroom.py"),
    "external-checkpoint-read-hint": ("rsi/external-read-hint-protocol-v1.json", "benchmarks/rsi_external_read_hint.py"),
    "repeat-external-budget-checkpoint": ("rsi/external-checkpoint-protocol-v1.json",
                                          "benchmarks/rsi_external_checkpoint.py"),
    "javascript-marker-free-files": ("rsi/js-file-precheck-protocol-v1.json", "benchmarks/rsi_js_file_precheck.py"),
    "javascript-negative-source-fast-path": ("rsi/js-scan-anchors-protocol-v1.json", "benchmarks/rsi_js_scan_anchors.py"),
    "javascript-timer-callback-scope": ("rsi/js-timer-scope-protocol-v1.json", "benchmarks/rsi_js_timer_scope.py"),
    "scenario-regret-dependence": ("rsi/regret-dependence-protocol-v1.json", "benchmarks/rsi_regret_dependence.py"),
    "scenario-regret-frontier": ("rsi/scenario-regret-protocol-v1.json", "benchmarks/rsi_scenario_regret.py"),
    "transferable-cache-scope-allocation": ("rsi/cache-allocation-transfer-protocol-v1.json",
                                           "benchmarks/rsi_cache_allocation_transfer.py"),
    "partitioned-cache-scope-replay": ("rsi/partitioned-cache-protocol-v1.json", "benchmarks/rsi_partitioned_cache.py"),
    "bounded-multi-order-scheduling": ("rsi/multi-order-scheduler-protocol-v1.json",
                                       "benchmarks/rsi_multi_order_scheduler.py"),
    "ignore-infeasible-scheduling-options": ("rsi/feasible-scheduler-protocol-v1.json",
                                            "benchmarks/rsi_feasible_scheduler.py"),
    "incomplete-candidate-evidence": ("rsi/evidence-completeness-protocol-v1.json",
                                      "benchmarks/rsi_evidence_completeness.py"),
    "paired-net-value-scenarios": ("rsi/paired-net-value-protocol-v1.json", "benchmarks/rsi_paired_net_value.py"),
    "ambleout-classified-replay-coverage": ("rsi/ambleout-response-coverage-protocol-v1.json",
                                           "benchmarks/rsi_ambleout_response_coverage.py"),
    "r2-conditional-publish-attempt-cost": ("rsi/r2-publish-contention-protocol-v1.json",
                                           "benchmarks/rsi_r2_publish_contention.py"),
    "r2-list-index-demand-warmup": ("rsi/r2-index-warmup-protocol-v1.json",
                                    "benchmarks/rsi_r2_index_warmup.py"),
    "r2-versioned-list-index-economics": ("rsi/r2-listing-economics-protocol-v1.json",
                                         "benchmarks/rsi_r2_listing_economics.py"),
    "r2-action-analytics-import": ("rsi/r2-operation-analytics-protocol-v1.json",
                                  "benchmarks/rsi_r2_operations_import.py"),
    "wrangler-r2-declaration-discovery": ("rsi/r2-binding-discovery-protocol-v1.json",
                                         "benchmarks/rsi_r2_binding_discovery.py"),
    "cloudflare-r2-rounded-catalog": ("rsi/cloudflare-r2-price-protocol-v1.json",
                                     "benchmarks/rsi_cloudflare_r2_prices.py"),
    "rounded-monthly-billable-quantities": ("rsi/billing-increments-protocol-v1.json",
                                           "benchmarks/rsi_billing_increments.py"),
    "postgres-self-time-meter-evidence": ("rsi/postgres-self-time-protocol-v1.json",
                                          "benchmarks/rsi_postgres_self_time.py"),
    "postgres-inclusive-function-time-additivity": ("rsi/postgres-inclusive-time-protocol-v1.json",
                                                    "benchmarks/rsi_postgres_inclusive_time.py"),
    "postgres-transaction-helper-evidence": ("rsi/postgres-function-evidence-protocol-v1.json",
                                             "benchmarks/rsi_postgres_function_evidence.py"),
    "rls-statement-invariant-helper-work": ("rsi/policy-invocations-protocol-v1.json",
                                          "benchmarks/rsi_policy_invocations.py"),
    "versioned-compression-verdict-reuse": ("rsi/compression-verdicts-protocol-v1.json",
                                           "benchmarks/rsi_compression_verdicts.py"),
    "prefix-only-compression-transfer": ("rsi/prefix-compression-protocol-v1.json",
                                         "benchmarks/rsi_prefix_compression.py"),
    "bounded-audit-history-frontier": ("rsi/audit-history-frontier-protocol-v1.json",
                                       "benchmarks/rsi_audit_history_frontier.py"),
    "offline-discovery-git-diff": ("rsi/local-diff-git-protocol-v1.json", "benchmarks/rsi_local_diff_git.py"),
    "offline-audit-git-object-access": ("rsi/local-audit-git-protocol-v1.json", "benchmarks/rsi_local_audit_git.py"),
    "audit-shared-pinned-blobs": ("rsi/audit-blob-batch-protocol-v1.json", "benchmarks/rsi_audit_blob_batch.py"),
    "worker-local-http-validator": ("rsi/scoped-http-validator-protocol-v1.json",
                                     "benchmarks/rsi_scoped_http_validator.py"),
    "offline-http-validator-replay": ("rsi/http-validator-replay-protocol-v1.json",
                                      "benchmarks/rsi_http_validator_replay.py"),
    "bounded-first-read-http-validator": ("rsi/lazy-http-validator-protocol-v1.json",
                                          "benchmarks/rsi_lazy_http_validator.py"),
    "conditional-payload-work-transfer": ("rsi/conditional-payload-protocol-v1.json",
                                          "benchmarks/rsi_conditional_payload.py"),
    "combined-response-token-residual": ("rsi/response-token-residual-protocol-v1.json",
                                        "benchmarks/rsi_response_token_residual.py"),
    "partial-token-quota-bounds": ("rsi/partial-token-bounds-protocol-v1.json",
                                  "benchmarks/rsi_partial_token_bounds.py"),
    "cache-retention-cost-inversion": ("rsi/cache-retention-cost-protocol-v1.json",
                                     "benchmarks/rsi_cache_retention_cost.py"),
    "timed-cache-residency-accounting": ("rsi/timed-cache-residency-protocol-v1.json",
                                        "benchmarks/rsi_cache_residency.py"),
    "reuse-full-footprint-cache-capacities": ("rsi/cache-fit-sharing-protocol-v1.json",
                                             "benchmarks/rsi_cache_fit_sharing.py"),
    "cache-absolute-age-cap": ("rsi/cache-age-cap-protocol-v1.json", "benchmarks/rsi_cache_age_cap.py"),
    "cache-idle-expiry-replay": ("rsi/cache-idle-expiry-protocol-v1.json", "benchmarks/rsi_cache_idle_expiry.py"),
    "prompt-shortening-under-cache-threshold": ("rsi/prompt-shortening-protocol-v1.json",
                                                "benchmarks/rsi_prompt_shortening.py"),
    "reconcile-ai-token-meters": ("rsi/token-reconciliation-protocol-v1.json", "benchmarks/rsi_token_usage.py"),
    "weighted-cache-object-admission": ("rsi/cache-admission-protocol-v1.json", "benchmarks/rsi_cache_admission.py"),
    "byte-capacity-cache-replay": ("rsi/byte-cache-protocol-v1.json", "benchmarks/rsi_byte_cache.py"),
    "measured-workload-partition-gate": ("rsi/measured-partition-protocol-v1.json",
                                         "benchmarks/rsi_workload_partition.py"),
    "transferable-coalescing-wait": ("rsi/coalescing-transfer-protocol-v1.json",
                                    "benchmarks/rsi_coalescing_transfer.py"),
    "instance-local-coalescing": ("rsi/coalescing-workers-protocol-v1.json", "benchmarks/rsi_coalescing_workers.py"),
    "coalescing-latency-constrained-selection": ("rsi/coalescing-selection-protocol-v1.json",
                                                "benchmarks/rsi_coalescing_selection.py"),
    "paired-baseline-provenance": ("rsi/paired-baseline-protocol-v1.json", "benchmarks/rsi_paired_baseline.py"),
    "unused-loop-closure-signal": ("rsi/js-unused-closure-protocol-v1.json", "benchmarks/rsi_js_unused_closure.py"),
    "shared-frozen-benchmark-runner": ("rsi/frozen-runner-protocol-v1.json", "benchmarks/rsi_frozen_runner.py"),
    "javascript-unbraced-loop-work": ("rsi/js-unbraced-protocol-v1.json", "benchmarks/rsi_js_unbraced.py"),
    "coalescing-wait-budget": ("rsi/coalescing-wait-protocol-v1.json", "benchmarks/rsi_coalescing_wait.py"),
    "coalescing-overlap-replay": ("rsi/coalescing-replay-protocol-v1.json", "benchmarks/rsi_coalescing_replay.py"),
    "timed-cache-replay": ("rsi/timed-cache-protocol-v1.json", "benchmarks/rsi_timed_cache.py"),
    "reuse-paired-evaluation-points": ("rsi/reused-paired-points-protocol-v1.json",
                                       "benchmarks/rsi_reused_pair_points.py"),
    "paired-sensitivity-interactions": ("rsi/paired-sensitivity-protocol-v1.json",
                                        "benchmarks/rsi_paired_sensitivity.py"),
    "batch-in-flight-counts": ("rsi/batch-in-flight-protocol-v1.json", "benchmarks/rsi_in_flight_counts.py"),
    "batch-budget-settlement": ("rsi/batch-settlement-protocol-v1.json", "benchmarks/rsi_batch_settlement.py"),
    "traffic-mix-decomposition": ("rsi/traffic-mix-protocol-v1.json", "benchmarks/rsi_traffic_mix.py"),
    "traffic-adjusted-attribution": ("rsi/traffic-adjusted-attribution-protocol-v1.json",
                                     "benchmarks/rsi_traffic_attribution.py"),
    "trace-evidence-sharing": ("rsi/trace-evidence-protocol-v1.json", "benchmarks/rsi_trace_evidence.py"),
    "irregular-forecast-duration": ("rsi/irregular-forecast-protocol-v1.json", "benchmarks/rsi_irregular_forecast.py"),
    "batch-trace-guidance": ("rsi/batch-guidance-protocol-v1.json", "benchmarks/rsi_batch_guidance.py"),
    "shared-static-route-traces": ("rsi/batch-trace-protocol-v1.json", "benchmarks/rsi_batch_trace.py"),
    "exact-policy-boundary": ("rsi/policy-precision-protocol-v1.json", "benchmarks/rsi_policy_precision.py"),
    "ambleout-archived-routes": ("rsi/ambleout-attribution-protocol-v1.json", "benchmarks/rsi_ambleout_attribution.py"),
    "exact-planning-order": ("rsi/plan-precision-protocol-v1.json", "benchmarks/rsi_plan_precision.py"),
    "decimal-input-bounds": ("rsi/decimal-bounds-protocol-v1.json", "benchmarks/rsi_decimal_bounds.py"),
    "net-value-precision": ("rsi/net-precision-protocol-v1.json", "benchmarks/rsi_net_precision.py"),
    "bounded-audit-ancestry": ("rsi/ancestry-audit-protocol-v1.json", "benchmarks/rsi_ancestry_audit.py"),
    "lazy-rsi-write-backends": ("rsi/write-imports-protocol-v1.json", "benchmarks/rsi_write_imports.py"),
    "specific-memory-priority": ("rsi/memory-priority-protocol-v1.json", "benchmarks/rsi_topic_priority.py"),
    "schedule-memory": ("rsi/schedule-memory-protocol-v1.json", "benchmarks/rsi_schedule_memory.py"),
    "route-rank-tail": ("rsi/route-rank-tail-protocol-v1.json", "benchmarks/rsi_route_rank_bound.py"),
    "route-change-bounds": ("rsi/route-change-bounds-protocol-v1.json", "benchmarks/rsi_route_change_bounds.py"),
    "vercel-group-attribution": ("rsi/vercel-attribution-protocol-v1.json", "benchmarks/rsi_vercel_attribution.py"),
    "vercel-beta-schedules": ("rsi/vercel-schedules-protocol-v1.json", "benchmarks/rsi_vercel_schedules.py"),
    "static-cron-attribution": ("rsi/cron-attribution-protocol-v1.json", "benchmarks/rsi_cron_attribution.py"),
    "measured-output-match": ("rsi/measured-outputs-protocol-v1.json", "benchmarks/rsi_measured_outputs.py"),
    "batch-budget-state": ("rsi/batch-budget-state-protocol-v1.json", "benchmarks/rsi_batch_budget_state.py"),
    "batched-admissions": ("rsi/batch-admission-protocol-v1.json", "benchmarks/rsi_batch_admission.py"),
    "policy-clock": ("rsi/policy-clock-protocol-v1.json", "benchmarks/rsi_policy_clock.py"),
    "cache-invalidation": ("rsi/cache-invalidation-protocol-v1.json", "benchmarks/rsi_cache_invalidation.py"),
    "cache-capacity-replay": ("rsi/cache-replay-protocol-v1.json", "benchmarks/rsi_cache_replay.py"),
    "javascript-iteration": ("rsi/javascript-iteration-protocol-v1.json", "benchmarks/rsi_js_iteration.py"),
    "selected-policy-scenario": ("rsi/selected-scenario-protocol-v1.json", "benchmarks/rsi_selected_scenario.py"),
    "meter-only-policy": ("rsi/meter-only-policy-protocol-v1.json", "benchmarks/rsi_meter_only_policy.py"),
    "consistent-pricing-clock": ("rsi/pricing-clock-protocol-v1.json", "benchmarks/rsi_pricing_clock.py"),
    "sensitivity-quote-effort": ("rsi/sensitivity-effort-protocol-v1.json", "benchmarks/rsi_sensitivity_effort.py"),
    "weekday-anomaly": ("rsi/seasonal-anomaly-protocol-v1.json", "benchmarks/rsi_weekday_anomaly.py"),
    "lazy-rsi-verification": ("rsi/lazy-verifier-protocol-v1.json", "benchmarks/rsi_lazy_verifier.py"),
    "reused-evidence-time": ("rsi/reused-evidence-protocol-v1.json", "benchmarks/rsi_reused_evidence.py"),
    "measured-window-match": ("rsi/policy-window-protocol-v1.json", "benchmarks/rsi_policy_window.py"),
    "guided-memory": ("rsi/guided-memory-protocol-v1.json", "benchmarks/rsi_guided_memory.py"),
    "weekday-validation": ("rsi/weekday-forecast-protocol-v1.json", "benchmarks/rsi_weekday_forecast.py"),
    "paired-scenario-frontier": ("rsi/paired-frontier-protocol-v1.json", "benchmarks/rsi_paired_frontier.py"),
    "interval-frontier": ("rsi/interval-frontier-protocol-v1.json", "benchmarks/rsi_interval_frontier.py"),
    "checkpoint-lifecycle": ("rsi/checkpoint-protocol-v1.json", "benchmarks/rsi_checkpoint.py"),
    "bounded-archive": ("rsi/archive-protocol-v1.json", "benchmarks/rsi_archive.py"),
    "diff-entrypoint-impact": ("rsi/diff-impact-protocol-v2.json", "benchmarks/rsi_diff_impact.py"),
    "shared-allowance": ("rsi/shared-allowance-protocol-v1.json", "benchmarks/rsi_shared_allowance.py"),
    "progress-summary": ("rsi/progress-summary-protocol-v1.json", "benchmarks/rsi_progress_summary.py"),
    "deep-log-audit": ("rsi/deep-audit-protocol-v1.json", "benchmarks/rsi_deep_audit.py"),
    "supabase-egress-split": ("rsi/supabase-egress-protocol-v1.json", "benchmarks/rsi_supabase_egress.py"),
    "cloudflare-offline-import": ("rsi/cloudflare-import-protocol-v1.json", "benchmarks/rsi_cloudflare_import.py"),
    "paced-retry": ("rsi/paced-retry-protocol-v1.json", "benchmarks/rsi_paced_retry.py"),
    "ambleout-route-graph": ("rsi/ambleout-source-protocol-v1.json", "benchmarks/rsi_ambleout_source.py"),
    "python-relative-imports": ("rsi/python-import-protocol-v1.json", "benchmarks/rsi_python_imports.py"),
    "route-meter-trace": ("rsi/route-trace-protocol-v1.json", "benchmarks/rsi_route_trace.py"),
    "unpriced-paths": ("rsi/optional-pricebook-protocol-v1.json", "benchmarks/rsi_optional_pricebook.py"),
    "lean-cli-startup": ("rsi/cli-cold-start-protocol-v1.json", "benchmarks/rsi_cli_startup.py"),
    "additive-windows": ("rsi/additive-windows-protocol-v1.json", "benchmarks/rsi_additive_windows.py"),
    "concurrent-recording": ("rsi/recording-concurrency-protocol-v1.json", "benchmarks/rsi_concurrent_recording.py"),
    "evidence-log-audit": ("rsi/evidence-audit-protocol-v1.json", "benchmarks/rsi_evidence_audit.py"),
    "stale-meter-observation": ("rsi/stale-meter-protocol-v1.json", "benchmarks/rsi_stale_meter.py"),
    "memory-outcomes": ("rsi/memory-outcome-protocol-v1.json", "benchmarks/rsi_memory_outcomes.py"),
    "python-iteration-fanout": ("rsi/python-iteration-protocol-v1.json", "benchmarks/rsi_python_iteration.py"),
    "bounded-sqlite-hints": ("rsi/sqlite-hints-protocol-v1.json", "benchmarks/rsi_sqlite_hints.py"),
    "sqlite-replay-fast-path": ("rsi/sqlite-replay-protocol-v1.json", "benchmarks/rsi_sqlite_replay.py"),
    "shared-budget-crossing": ("rsi/budget-crossing-protocol-v1.json", "benchmarks/rsi_budget_crossing.py"),
    "legacy-baseline": ("rsi/legacy-baseline-protocol-v1.json", "benchmarks/rsi_legacy_baseline.py"),
    "batch-evidence-inputs": ("rsi/batch-input-protocol-v1.json", "benchmarks/rsi_batch_inputs.py"),
    "relative-git-inventory": ("rsi/git-relative-protocol-v1.json", "benchmarks/rsi_relative_git.py"),
    "brief-graph-effort": ("rsi/brief-graph-protocol-v1.json", "benchmarks/rsi_brief_graph.py"),
    "ambleout-demand": ("rsi/ambleout-demand-protocol-v1.json", "benchmarks/rsi_ambleout_demand.py"),
    "policy-demand-match": ("rsi/policy-demand-protocol-v1.json", "benchmarks/rsi_policy_demand.py"),
    "focused-coverage": ("rsi/focused-coverage-protocol-v1.json", "benchmarks/rsi_focus_coverage.py"),
    "evidence-provenance": ("rsi/provenance-protocol-v1.json", "benchmarks/rsi_provenance.py"),
    "sweep-effort": ("rsi/sweep-effort-protocol-v1.json", "benchmarks/rsi_sweep_effort.py"),
    "concurrent-revision": ("rsi/concurrent-cache-protocol-v1.json", "benchmarks/rsi_concurrent.py"),
    "bounded-planning": ("rsi/scheduler-protocol-v1.json", "benchmarks/rsi_scheduler.py"),
    "bounded-authority": ("rsi/authority-protocol-v1.json", "benchmarks/rsi_authority.py"),
    "usage-coverage": ("rsi/coverage-protocol-v1.json", "benchmarks/rsi_coverage.py"),
    "revision-reuse": ("rsi/round4-protocol-v1.json", "benchmarks/rsi_round4.py"),
    "measurement-latency": ("rsi/round4-protocol-v1.json", "benchmarks/rsi_round4.py"),
    "reuse-sweep": ("rsi/round3-protocol-v1.json", "benchmarks/rsi_round3.py"),
    "event-forecast": ("rsi/round3-protocol-v1.json", "benchmarks/rsi_round3.py"),
    "regime-confirmation": ("rsi/round2-protocol-v1.json", "benchmarks/rsi_round2.py"),
    "meter-coupling": ("rsi/round2-protocol-v1.json", "benchmarks/rsi_round2.py"),
    "context": ("rsi/context-protocol-v1.json", "benchmarks/rsi_context.py"),
    "diff-scan": ("rsi/protocol-v1.json", "benchmarks/rsi.py"),
    "forecast": ("rsi/protocol-v1.json", "benchmarks/rsi.py"),
}


def commit_history(git, *, limit=512, tips=("HEAD",)):
    """Keep a bounded positive ancestry proof from the local Git revision walk."""
    try:
        raw = git("rev-list", "--parents", f"--max-count={limit}", *tips)
        if len(raw) > 2 * 1024 * 1024:
            return {}
        graph = {}
        for line in raw.decode("ascii").splitlines():
            commit, *parents = map(commit_hash, line.split())
            graph[commit] = parents
        return graph if len(graph) <= limit else {}
    except (OSError, ValueError, SubprocessError):
        return {}


def audit_history(git, revisions):
    history = commit_history(git)
    if len(history) < 512:
        return history
    older_refs = {revision.split(":", 1)[0] for revision in revisions} - history.keys()
    if len(older_refs) < 3:
        return history
    frontier = {parent for parents in history.values() for parent in parents if parent not in history}
    if not 1 <= len(frontier) <= 32:
        return history
    older = commit_history(git, limit=1536, tips=sorted(frontier))
    if (older_refs.isdisjoint(older)
            or any(commit in history and history[commit] != parents for commit, parents in older.items())):
        return history
    return history | older


def has_ancestor(history, ancestor, tip):
    if not history or ancestor not in history or tip not in history:
        return False
    pending = [tip]
    checked = set()
    while pending:
        commit = pending.pop()
        if commit == ancestor:
            return True
        if commit in history and commit not in checked:
            checked.add(commit)
            pending.extend(history[commit])
    return False


def verify_revision(anchor, baseline, candidate, git, history=None):
    candidate = commit_hash(candidate)
    if (not history or candidate not in history) and git("cat-file", "-t", candidate).strip() != b"commit":
        raise ValueError("candidate must name a commit")
    parent = anchor
    if baseline is not None:
        parent = commit_hash(baseline)
        if anchor != parent and not has_ancestor(history, anchor, parent):
            git("merge-base", "--is-ancestor", anchor, parent)
    if not has_ancestor(history, parent, candidate):
        git("merge-base", "--is-ancestor", parent, candidate)


def verify_paired_baseline(report, suite, anchor, digest, baseline, scenarios, git, history):
    versioned(report)
    if (report["suite"] != suite or report["protocol_anchor"] != anchor or report["protocol_digest"] != digest
            or report["candidate_dirty"] is not False or report["passed"] is not None
            or "baseline_commit" in report or not isinstance(report["rows"], dict)
            or report["rows"].keys() != scenarios):
        raise ValueError("expected an unpaired clean baseline for the frozen experiment")
    measured = commit_hash(report["candidate_base"])
    try:
        verify_revision(anchor, None, measured, git, history)
        if not has_ancestor(history, measured, baseline):
            git("merge-base", "--is-ancestor", measured, baseline)
    except SubprocessError:
        raise ValueError("baseline measurement revision is outside its recorded history") from None


def verify_worktree_check(report, inputs):
    if ("benchmarks/frozen_checked.py" in inputs
            and report.get("worktree_check") != "tracked-and-untracked"):
        raise ValueError("checked experiment requires a worktree receipt")


def evidence_availability(requirements, candidate, control):
    if not control or not isinstance(requirements, dict) or not requirements or requirements.keys() - candidate.keys():
        raise ValueError("required evidence must name scenarios in a paired trial")
    missing = failed = False
    for name, fields in requirements.items():
        if not isinstance(fields, dict) or set(fields) != {"measurements", "quality_checks"}:
            raise ValueError("required evidence must declare measurements and quality checks")
        measures, checks = fields["measurements"], fields["quality_checks"]
        if not isinstance(measures, list) or not isinstance(checks, list) or not 1 <= len(measures) + len(checks) <= 16:
            raise ValueError("declare 1–16 required evidence fields per scenario")
        names = {identifier(field) for field in (*measures, *checks)}
        if len(names) != len(measures) + len(checks):
            raise ValueError("required evidence fields must be distinct")
        for row, is_control in ((control[name], True), (candidate[name], False)):
            if not isinstance(row, dict) or names - row.keys():
                raise ValueError("supply each declared observation, using null when unavailable")
            for field in measures:
                if row[field] is None:
                    missing = True
                else:
                    number(row[field], signed=True)
            for field in checks:
                value = row[field]
                if value is None:
                    missing = True
                elif type(value) is not bool or (is_control and not value):
                    raise ValueError("a quality check must be boolean and the baseline must pass")
                elif not value:
                    failed = True
    return False if failed else None if missing else True


def pinned_trial_revisions(suite, anchor, baseline, paths):
    revisions = [f"{anchor}:{path}" for path in paths]
    if suite not in BASELINE_FREE_SUITES:
        revisions.append(f"{commit_hash(baseline)}:rsi/evidence/{suite}-baseline.json")
    return revisions


def audit_revision_paths(state, decisions):
    revisions = {}
    for entry in decisions.values():
        try:
            suite = entry["suite"]
            anchor = commit_hash(entry.get("protocol_anchor", state["protocol_anchor"]))
            baseline = HISTORICAL_BASELINES.get(suite) or entry.get("baseline_commit")
            paths = (*SUITES[suite], *FROZEN_INPUTS.get(suite, ()))
            revisions.update(dict.fromkeys(pinned_trial_revisions(suite, anchor, baseline, paths)))
        except (TypeError, ValueError, KeyError):
            # The individual verdict still validates malformed state and reports the failure.
            continue
    return list(revisions)


def matches_worktree_pin(path, pinned):
    with path.open("rb") as stream:
        return stream.read(len(pinned) + 1) == pinned


class AuditWorktreePins:
    """Reuse successful byte comparisons and confirm reused files at audit end."""

    def __init__(self, root, shared_paths):
        self.shared_paths = {root / path for path in shared_paths}
        self.checked = {}
        self.reused = set()
        self.bytes_left = 4 * 1024 * 1024

    def __call__(self, path, pinned):
        if self.checked.get(path) == pinned:
            self.reused.add(path)
            return True
        matched = matches_worktree_pin(path, pinned)
        if matched and path in self.shared_paths and path not in self.checked and len(pinned) <= self.bytes_left:
            self.checked[path] = pinned
            self.bytes_left -= len(pinned)
        return matched

    def still_current(self):
        try:
            return all(matches_worktree_pin(path, self.checked[path]) for path in sorted(self.reused))
        except OSError:
            return False


def verdict(state, evidence, entry, *, root, git, frozen_blobs, history=None, worktree_pin=None):
    versioned(evidence)
    entry = entry or {}
    anchor = commit_hash(entry.get("protocol_anchor", state["protocol_anchor"]))
    if evidence["protocol_anchor"] != anchor:
        raise ValueError("report uses a different protocol anchor")
    suite = evidence["suite"]
    protocol_path, runner = SUITES[suite]
    historical_baseline = HISTORICAL_BASELINES.get(suite)
    baseline = historical_baseline or entry.get("baseline_commit")
    inputs = FROZEN_INPUTS.get(suite, ())
    verify_worktree_check(evidence, inputs)
    paired_runner = "benchmarks/frozen.py" in inputs
    if (paired_runner or "baseline_commit" in evidence) and evidence.get("baseline_commit") != baseline:
        raise ValueError("report uses a different baseline revision")
    verify_revision(historical_baseline or anchor, None if historical_baseline else baseline,
                    evidence.get("candidate_base"), git, history)
    pinned_paths = (protocol_path, runner)
    revisions = pinned_trial_revisions(suite, anchor, baseline, (*pinned_paths, *inputs))
    protocol_bytes, runner_bytes, *remaining = frozen_blobs(revisions)
    input_blobs, baseline_blobs = remaining[:len(inputs)], remaining[len(inputs):]
    match_pin = matches_worktree_pin if worktree_pin is None else worktree_pin
    if any(not match_pin(root / path, pinned) for path, pinned in zip(inputs, input_blobs)):
        raise ValueError("archived fixture differs from its anchor")
    digest = hashlib.sha256()
    for path, pinned in zip(pinned_paths, (protocol_bytes, runner_bytes)):
        if not match_pin(root / path, pinned):
            raise ValueError("protocol or runner changed; begin a reviewed protocol revision")
        digest.update(pinned)
    if digest.hexdigest() != evidence["protocol_digest"]:
        raise ValueError("report fingerprint does not match the pinned evaluation")
    protocol = decode_json(protocol_bytes)
    contract = protocol["suites"][suite]
    rows = evidence["rows"]
    if set(rows) != set(contract["scenarios"]) or type(evidence["passed"]) is not bool:
        raise ValueError("report must contain a complete paired experiment")
    ratio = number(contract.get("max_ratio", 1))
    baseline_report = json.loads(baseline_blobs[0]) if baseline_blobs else None
    if historical_baseline and baseline_report["protocol_anchor"] != anchor:
        raise ValueError("historical baseline uses a different protocol anchor")
    if paired_runner:
        verify_paired_baseline(baseline_report, suite, anchor, evidence["protocol_digest"], baseline,
                               set(contract["scenarios"]), git, history)
        verify_worktree_check(baseline_report, inputs)
    reference = baseline_report["rows"] if baseline_report is not None else None
    if "required_evidence" in contract:
        available = evidence_availability(contract["required_evidence"], rows, reference)
        if available is not True:
            if evidence["passed"] or evidence["candidate_dirty"] is not False:
                raise ValueError("record a clean report without claiming a pass on incomplete or failed evidence")
            return available
    if suite == "diff-scan":
        passed = all(row["quality_passed"] is True
                     and row["baseline_findings"] == reference[key]["baseline_findings"]
                     and row["baseline"]["reads"] == reference[key]["baseline"]["reads"]
                     and number(row["candidate"]["reads"]) <= ratio * number(row["baseline"]["reads"])
                     for key, row in rows.items())
    elif suite == "context":
        passed = all(row["quality_passed"] is True
                     and row["full_json_bytes"] == reference[key]["full_json_bytes"]
                     and row["full_findings"] == reference[key]["full_findings"]
                     and number(row["candidate_json_bytes"]) <= ratio * number(row["full_json_bytes"])
                     for key, row in rows.items())
    elif suite == "forecast":
        passed = all(number(row["candidate_error"]) <= ratio * number(row["baseline_error"])
                     for row in rows.values())
    elif suite == "regime-confirmation":
        errors = [(number(row["baseline_error"]), number(row["candidate_error"])) for row in rows.values()]
        passed = all(after <= before for before, after in errors) and any(
            after < before for before, after in errors)
    else:
        def decimal_or_none(value):
            return None if value is None else number(value, signed=True)

        if suite == "meter-coupling":
            passed = all(number(row["baseline"]) == number(reference[key]["baseline"])
                         and decimal_or_none(row["observed_delta"]) == decimal_or_none(reference[key]["expected_delta"])
                         and row["observed_direction"] == reference[key]["expected_direction"]
                         for key, row in rows.items())
        elif suite == "reuse-sweep":
            def decimals(values):
                return [decimals(value) if isinstance(value, list) else decimal_or_none(value)
                        for value in values]

            passed = all(number(row["baseline"]) == number(reference[key]["baseline"])
                         and all(decimals(row["observed_" + metric]) == decimals(reference[key]["expected_" + metric])
                                 for metric in ("deltas", "brackets", "ties"))
                         for key, row in rows.items())
        elif suite == "event-forecast":
            passed = all(row["unchanged_default"] is True
                         and row["actual"] == reference[key]["actual"]
                         and number(row["baseline_error"]) == number(reference[key]["baseline_error"])
                         and number(row["candidate_error"]) == number(reference[key]["expected_event_error"])
                         for key, row in rows.items())
        elif suite == "measurement-latency":
            passed = True
            for key, row in rows.items():
                expected = reference[key]["expected"]
                observed = dict(row["observed"])
                if "rate" in observed:
                    observed["rate"] = number(observed["rate"])
                passed &= observed == expected and number(row["baseline_rate"]) == number(reference[key]["baseline_rate"])
        elif suite == "usage-coverage":
            passed = all(row["observed"] == reference[key]["expected"]
                         and number(row["observed_invocations"]) == reference[key]["archive_invocations"]
                         and row["coverage"] == ("complete" if all(value == "matched" for value in
                                                                 reference[key]["expected"].values()) else "partial")
                         for key, row in rows.items())
        elif suite == "batch-trace-guidance":
            passed = all(row["safe"] is True and row["ids"] == contract["ids"].get(key)
                         and row["calls"] == (0 if key in contract["invalid"] else 1)
                         and (key in contract["invalid"] or row["tags"] == reference[key]["tags"])
                         and (key not in contract["smaller"] or 2 * number(row["bytes"]) <=
                              number(reference[key]["bytes"]))
                         and (key != "single" or row["digest"] == reference[key]["digest"])
                         for key, row in rows.items())
        elif suite == "irregular-forecast-duration":
            errors = []
            for key, row in rows.items():
                same = ("current", "baseline", "actual")
                if any(number(row[field]) != number(reference[key][field]) for field in same):
                    raise ValueError("irregular forecast uses different holdout evidence")
                current, before, actual = (number(row[field]) for field in same)
                after = number(row["candidate"])
                if after < current:
                    raise ValueError("forecast falls below already measured use")
                errors.append((abs(before - actual), abs(after - actual)))
            passed = (all(after <= before for before, after in errors)
                      and sum(after < before for before, after in errors) >= contract["minimum_improved"])
        elif suite == "trace-evidence-sharing":
            passed = all(row["digest"] == reference[key]["digest"] and row["error"] == reference[key]["error"]
                         and number(row["reads"]) <= number(contract["target_max_ratio"].get(key, 1)) *
                         number(reference[key]["reads"]) for key, row in rows.items())
        elif suite == "traffic-adjusted-attribution":
            passed = all(row["traffic"] == contract["expected"][key]
                         and row["raw"] == (None if key == "invalid-count" else reference[key]["raw"])
                         for key, row in rows.items())
        elif suite == "traffic-mix-decomposition":
            passed = all(row["crude"] == reference[key]["crude"]
                         and row.get("components") == contract["components"].get(key)
                         and row.get("blockers") == contract["blocked"].get(key)
                         and row.get("error") == contract["errors"].get(key)
                         and ("components" not in row or row["components"][0] == row["crude"])
                         for key, row in rows.items())
        elif suite == "batch-budget-settlement":
            passed = all(row["effort"] == contract["targets"][key]
                         and row["after"] == (reference[key]["before"] if key in contract["atomic"] else
                                              reference[key]["after"])
                         and all(row[field] == reference[key][field] for field in ("before", "extra", "error"))
                         for key, row in rows.items())
        elif suite == "batch-in-flight-counts":
            passed = all(row["queries"] == contract["queries"][key]
                         and {field: value for field, value in row.items() if field != "queries"}
                         == {field: value for field, value in reference[key].items() if field != "queries"}
                         for key, row in rows.items())
        elif suite == "paired-sensitivity-interactions":
            passed = all(row["interaction"] == contract["expected"][key]
                         and row["digest"] == (None if "error" in (row["interaction"] or {}) else
                                               reference[key]["digest"])
                         and number(row["quotes"]) <= number(reference[key]["quotes"]) + (
                             0 if key in contract["no_extra_quotes"] else
                             4 * (row["interaction"] or {}).get("pairs", 0))
                         for key, row in rows.items())
        elif suite == "reuse-paired-evaluation-points":
            passed = all(row["digest"] == reference[key]["digest"] and row["independent"] is True
                         and number(row["evaluations"]) <= number(contract["evaluation_limits"][key])
                         and number(row["quotes"]) <= number(reference[key]["quotes"])
                         for key, row in rows.items())
        elif suite == "timed-cache-replay":
            passed = True
            for key, row in rows.items():
                if key in contract["errors"]:
                    passed &= row["error"] == contract["errors"][key]
                elif key == "legacy":
                    passed &= row["digest"] == reference[key]["digest"]
                else:
                    passed &= row["oracle"] is True
                    if key in contract["differences"]:
                        before = reference[key]["capacities"]
                        differences = [after["origin_requests"] - prior["origin_requests"]
                                       for prior, after in zip(before, row["capacities"], strict=True)]
                        passed &= differences == contract["differences"][key]
        elif suite == "coalescing-overlap-replay":
            passed = all(row.get("error") == contract["errors"][key] if key in contract["errors"] else
                         row["oracle"] is True and row["standalone"] == reference[key]["standalone"]
                         and (key not in contract["target"] or row["changes"] == contract["target"][key])
                         for key, row in rows.items())
        elif suite == "coalescing-wait-budget":
            passed = True
            for key, row in rows.items():
                if key in contract["errors"]:
                    passed &= row.get("error") == contract["errors"][key]
                    continue
                passed &= row["raw"] == reference[key]["raw"]
                bounded = row["bounded"]
                if key == "ordinary":
                    passed &= bounded is None
                    continue
                passed &= (row["correct"] is True and
                           number(bounded["max_extra_latency_ms"]) <= number(bounded["wait_budget_ms"]))
                if key in contract["target"]:
                    values = dict(fallbacks=bounded["fallback_requests"], avoided=bounded["avoided_origin_requests"],
                                  extra=bounded["max_extra_latency_ms"])
                    passed &= values == contract["target"][key]
        elif suite == "javascript-unbraced-loop-work":
            passed = (all(all(row[field] == reference[key][field] for field in ("calls", "files", "truncated"))
                          and row["lines"] == ([1] if row["calls"][1] > row["calls"][0]
                                                and key not in contract["unsupported"] else [])
                          for key, row in rows.items())
                      and sum(bool(row["lines"]) and not reference[key]["lines"] for key, row in rows.items())
                      >= contract["minimum_new"])
        elif suite == "shared-frozen-benchmark-runner":
            passed = (all(row["observed"] == contract["expected"][key]
                          and number(row["git_calls"]) <= number(contract["max_git_calls"])
                          and (key not in contract["parity"] or row["body"] == reference[key]["body"])
                          for key, row in rows.items())
                      and number(rows["clean"]["git_calls"]) < number(reference["clean"]["git_calls"]))
        elif suite == "unused-loop-closure-signal":
            passed = all(all(row[field] == reference[key][field] for field in ("calls", "files", "truncated"))
                         and (0 < len(row["lines"]) <= len(reference[key]["lines"])
                              if row["calls"][1] > row["calls"][0] or key in contract["conservative"]
                              else not row["lines"])
                         for key, row in rows.items())
            removed = sum(bool(reference[key]["lines"]) and not row["lines"] for key, row in rows.items())
            passed &= removed >= contract["minimum_removed"]
        elif suite == "paired-baseline-provenance":
            passed = (all(row["accepted"] is (key in contract["accepted"]) for key, row in rows.items())
                      and all(number(rows[key]["git_calls"]) <= number(reference[key]["git_calls"])
                              for key in contract["accepted"])
                      and any(row["accepted"] and not rows[key]["accepted"] for key, row in reference.items()))
        elif suite == "coalescing-latency-constrained-selection":
            passed = all(row["raw"] == reference[key]["raw"]
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and
                              (key not in contract["choices"] or row["choice"] == contract["choices"][key]))
                         and row["fixtures"] == (60 if key == "seeded" else 1) for key, row in rows.items())
        elif suite == "instance-local-coalescing":
            passed = all(row["raw"] == reference[key]["raw"] and row["independent"] is True
                         and row["fixtures"] == (40 if key == "seeded" else 1)
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and
                              (key not in contract["choices"] or row["choice"] == contract["choices"][key]))
                         for key, row in rows.items())
        elif suite == "transferable-coalescing-wait":
            passed = (all(row["verified"] is True and row["control"] == reference[key]["control"]
                          and number(row["control"]["extra"]) <= number(row["limit"])
                          and number(row["candidate"]["extra"]) <= number(row["limit"])
                          and number(row["candidate"]["origins"]) <= number(row["control"]["origins"])
                          for key, row in rows.items())
                      and sum(number(row["candidate"]["origins"]) < number(row["control"]["origins"])
                              for row in rows.values()) >= contract["minimum_better"])
        elif suite == "d1-query-row-evidence":
            passed = rows == contract["expected"] and all(value is None for value in reference.values())
        elif suite == "wrangler-d1-binding-evidence":
            passed = all(not reference[name]["paths"] and row["paths"] == target.get("paths", [])
                         and row["counts"] == target.get("counts", [])
                         and row["size"] == target.get("size", len(row["counts"]))
                         and row["omitted"] == target.get("omitted", 0)
                         and row["meters"] == (contract["meters"] if target else [])
                         and row["picked"] == ([["d1"], ["d1"]] if target else [[], []])
                         and row["source_shape"] is True and row["graph"] is True and row["private"] is True
                         and all(row[key] == reference[name][key] for key in ("reads", "parses", "existing"))
                         for name, target in contract["expected"].items() for row in (rows[name],))
        elif suite == "d1-storage-database-tariff":
            passed = (rows["existing"] == reference["existing"]
                      and all(rows[name] == expected and reference[name] is None
                              for name, expected in contract["expected"].items()))
        elif suite == "wrangler-durable-object-binding-evidence":
            from benchmarks.rsi_durable_binding import compare as compare_durable_bindings

            passed = compare_durable_bindings(rows, reference, contract)
        elif suite == "d1-partial-index-tradeoff":
            from benchmarks.rsi_d1_partial_index import compare as compare_d1_indexes

            passed = compare_d1_indexes(rows, reference, contract)
        elif suite == "matched-demand-cost-sweep":
            passed = rows["legacy"] == reference["legacy"] and all(
                rows[name] == expected and reference[name] is None for name, expected in contract["expected"].items())
        elif suite == "reuse-first-matched-sweep-sample":
            passed = all(row == dict(reference[name], quotes=reference[name]["quotes"] - contract["quotes_saved"][name])
                         and (not row["samples"] or name == "legacy" or row["quotes"] == 2 * row["samples"])
                         for name, row in rows.items())
        elif suite == "affine-bill-crossover":
            from benchmarks.rsi_affine_bill_crossover import compare as compare_affine_crossover

            passed = compare_affine_crossover(rows, reference, contract)
        elif suite == "priced-meter-demand-ranges":
            from benchmarks.rsi_meter_demand_prices import compare as compare_meter_ranges

            passed = compare_meter_ranges(rows, reference, contract)
        elif suite == "derive-exact-affine-workload-axis":
            from benchmarks.rsi_exact_workload_axis import compare as compare_workload_axis

            passed = compare_workload_axis(rows, reference, contract)
        elif suite == "joint-affine-account-curves":
            from benchmarks.rsi_joint_affine_curves import compare as compare_joint_curves

            passed = compare_joint_curves(rows, reference, contract)
        elif suite == "price-joint-workload-axis":
            from benchmarks.rsi_joint_workload_axis import compare as compare_joint_workload_axis

            passed = compare_joint_workload_axis(rows, reference, contract)
        elif suite == "constant-cost-workload-axis":
            from benchmarks.rsi_constant_cost_workload import compare as compare_constant_cost_axis

            passed = compare_constant_cost_axis(rows, reference, contract)
        elif suite == "rounded-demand-crossover-bounds":
            from benchmarks.rsi_rounded_crossover_bounds import compare as compare_rounded_crossover

            passed = compare_rounded_crossover(rows, reference, contract)
        elif suite == "rounded-crossover-boundary-refinement":
            from benchmarks.rsi_rounded_crossover_segments import compare as compare_rounded_segments

            passed = compare_rounded_segments(rows, reference, contract)
        elif suite == "price-rounded-workload-axis":
            from benchmarks.rsi_rounded_workload_axis import compare as compare_rounded_workload_axis

            passed = compare_rounded_workload_axis(rows, reference, contract)
        elif suite == "reuse-rounded-pricing-curves":
            from benchmarks.rsi_rounded_curve_reuse import compare as compare_rounded_reuse

            passed = compare_rounded_reuse(rows, reference, contract)
        elif suite == "reuse-governor-pacing-limits":
            from benchmarks.rsi_governor_pacing_reuse import compare as compare_pacing_reuse

            passed = compare_pacing_reuse(rows, reference, contract)
        elif suite == "reuse-unchanged-ledger-retry-hints":
            from benchmarks.rsi_governor_retry_memo import compare as compare_retry_memo

            passed = compare_retry_memo(rows, reference, contract)
        elif suite == "model-reference-progressive-paths":
            from benchmarks.rsi_model_reference_paths import compare as compare_model_reference_paths

            passed = compare_model_reference_paths(rows, reference, contract)
        elif suite == "bounded-archived-lesson-search":
            from benchmarks.rsi_archived_lesson_search import compare as compare_archived_lesson_search

            passed = compare_archived_lesson_search(rows, reference, contract)
        elif suite == "support-larger-legacy-lesson-snapshots":
            from benchmarks.rsi_legacy_lesson_snapshots import compare as compare_legacy_lesson_snapshots

            passed = compare_legacy_lesson_snapshots(rows, reference, contract)
        elif suite == "durable-object-compute-tariff":
            passed = rows["prior-catalog"] == reference["prior-catalog"] and all(
                rows[name] == expected and reference[name] is None for name, expected in contract["expected"].items())
        elif suite == "durable-object-duration-replay":
            from benchmarks.rsi_durable_duration import compare as compare_durable_duration

            passed = compare_durable_duration(rows, reference, contract)
        elif suite == "durable-object-rated-requests":
            passed = rows == contract["expected"] and all(row is None for row in reference.values())
        elif suite == "durable-object-alarm-write-dedup":
            from benchmarks.rsi_durable_alarm import compare as compare_durable_alarm

            passed = compare_durable_alarm(rows, reference, contract)
        elif suite == "durable-object-alarm-memo":
            from benchmarks.rsi_durable_alarm_memo import compare as compare_durable_alarm_memo

            passed = compare_durable_alarm_memo(rows, reference, contract)
        elif suite == "single-read-project-aliases":
            from benchmarks.rsi_tsconfig_reads import compare as compare_alias_reads

            passed = compare_alias_reads(rows, reference, contract)
        elif suite == "bounded-import-resolution-reuse":
            from benchmarks.rsi_import_resolution_reuse import compare as compare_import_resolution

            passed = compare_import_resolution(rows, reference, contract)
        elif suite == "durable-object-bounded-cursor":
            from benchmarks.rsi_durable_cursor import compare as compare_durable_cursor

            passed = compare_durable_cursor(rows, reference, contract)
        elif suite == "durable-object-cursor-evidence":
            passed = rows == contract["expected"] and all(row is None for row in reference.values())
        elif suite == "wrangler-durable-object-export-evidence":
            from benchmarks.rsi_durable_exports import compare as compare_durable_exports

            passed = compare_durable_exports(rows, reference, contract)
        elif suite == "durable-object-io-placement":
            from benchmarks.rsi_durable_placement import compare as compare_durable_placement

            passed = compare_durable_placement(rows, reference, contract)
        elif suite == "durable-object-isolate-layout-bounds":
            from benchmarks.rsi_durable_isolate_layout import compare as compare_isolate_bounds

            passed = compare_isolate_bounds(rows, reference, contract)
        elif suite == "durable-object-placement-search":
            from benchmarks.rsi_durable_placement_search import compare as compare_placement_search

            passed = compare_placement_search(rows, reference, contract)
        elif suite == "durable-object-independent-routing":
            from benchmarks.rsi_durable_independent_routing import compare as compare_independent_routing

            passed = compare_independent_routing(rows, reference, contract)
        elif suite == "durable-object-external-gate-signal":
            from benchmarks.rsi_durable_external_gate import compare as compare_external_gate

            passed = compare_external_gate(rows, reference, contract)
        elif suite == "scoped-durable-gate-guidance":
            from benchmarks.rsi_durable_gate_guidance import compare as compare_durable_gate_guidance

            passed = compare_durable_gate_guidance(rows, reference, contract)
        elif suite == "durable-object-analytics-estimates":
            from benchmarks.rsi_durable_analytics import compare as compare_durable_analytics

            passed = compare_durable_analytics(rows, reference, contract)
        elif suite == "durable-object-rpc-session-shapes":
            from benchmarks.rsi_durable_rpc_sessions import compare as compare_rpc_shapes

            passed = compare_rpc_shapes(rows, reference, contract)
        elif suite == "bounded-alias-prefix-screen":
            from benchmarks.rsi_alias_prefix_screen import compare as compare_alias_prefixes

            passed = compare_alias_prefixes(rows, reference, contract)
        elif suite == "hash-prefixed-typescript-aliases":
            from benchmarks.rsi_hash_path_alias import compare as compare_hash_aliases

            passed = compare_hash_aliases(rows, reference, contract)
        elif suite == "node-exact-local-package-imports":
            from benchmarks.rsi_node_package_imports import compare as compare_node_imports

            passed = compare_node_imports(rows, reference, contract)
        elif suite == "node-local-package-import-patterns":
            from benchmarks.rsi_node_import_patterns import compare as compare_node_patterns

            passed = compare_node_patterns(rows, reference, contract)
        elif suite == "node-provider-package-aliases":
            from benchmarks.rsi_node_provider_aliases import compare as compare_node_providers

            passed = compare_node_providers(rows, reference, contract)
        elif suite == "forecast-and-peak-reference-context":
            from benchmarks.rsi_forecast_capacity_context import compare as compare_capacity_context

            passed = compare_capacity_context(rows, reference, contract)
        elif suite == "serial-worker-headroom-scheduling":
            from benchmarks.rsi_serial_worker_headroom import compare as compare_serial_headroom

            passed = compare_serial_headroom(rows, reference, contract)
        elif suite == "reuse-shared-headroom-profile":
            from benchmarks.rsi_prepare_schedule_profile import compare as compare_profile_preparation

            passed = compare_profile_preparation(rows, reference, contract)
        elif suite == "joint-phase-headroom-scenarios":
            from benchmarks.rsi_joint_phase_scenarios import compare as compare_joint_schedule

            passed = compare_joint_schedule(rows, reference, contract)
        elif suite == "variable-phase-headroom-scheduling":
            from benchmarks.rsi_variable_phase_headroom import compare as compare_variable_headroom

            passed = compare_variable_headroom(rows, reference, contract)
        elif suite == "phase-aware-headroom-scheduling":
            from benchmarks.rsi_phase_headroom import compare as compare_headroom

            passed = compare_headroom(rows, reference, contract)
        elif suite == "bound-aligned-peak-overlays":
            from benchmarks.rsi_aligned_peak_overlay import compare as compare_peak_overlay

            passed = compare_peak_overlay(rows, reference, contract)
        elif suite == "realtime-private-authorization-pool":
            from benchmarks.rsi_private_publisher_pool import compare as compare_private_pool

            passed = compare_private_pool(rows, reference, contract)
        elif suite == "supabase-realtime-transport-discovery":
            from benchmarks.rsi_supabase_realtime_discovery import compare as compare_supabase_transport

            passed = compare_supabase_transport(rows, reference, contract)
        elif suite == "supabase-realtime-send-only-transport":
            from benchmarks.rsi_supabase_send_only import compare as compare_supabase_send_only

            passed = compare_supabase_send_only(rows, reference, contract)
        elif suite == "supabase-realtime-usage-rating":
            from benchmarks.rsi_supabase_realtime_rating import compare as compare_realtime_ratings

            passed = compare_realtime_ratings(rows, reference, contract)
        elif suite == "supabase-realtime-packages":
            from benchmarks.rsi_supabase_realtime_tariff import compare as compare_realtime_tariff

            passed = compare_realtime_tariff(rows, reference, contract)
        elif suite == "cloudflare-kv-monthly-tariff":
            from benchmarks.rsi_cloudflare_kv_tariff import compare as compare_kv_tariff

            passed = compare_kv_tariff(rows, reference, contract)
        elif suite == "cloudflare-kv-read-shapes":
            from benchmarks.rsi_cloudflare_kv_read_shapes import compare as compare_kv_reads

            passed = compare_kv_reads(rows, reference, contract)
        elif suite == "wrangler-kv-binding-evidence":
            from benchmarks.rsi_cloudflare_kv_binding import compare as compare_kv_binding

            passed = compare_kv_binding(rows, reference, contract)
        elif suite == "cloudflare-kv-list-metadata":
            from benchmarks.rsi_cloudflare_kv_list_metadata import compare as compare_kv_list_metadata

            passed = compare_kv_list_metadata(rows, reference, contract)
        elif suite == "ci-tip-checkout-depth":
            from benchmarks.rsi_ci_checkout_depth import compare as compare_ci_depth

            passed = compare_ci_depth(rows, reference, contract)
        elif suite == "ci-full-history-partial-checkout":
            from benchmarks.rsi_ci_partial_checkout import compare as compare_partial_checkout

            passed = compare_partial_checkout(rows, reference, contract)
        elif suite == "next-static-route-catalog":
            from benchmarks.rsi_next_build_routes import compare as compare_next_catalog

            passed = compare_next_catalog(rows, reference, contract)
        elif suite == "next-static-build-fetch-evidence":
            from benchmarks.rsi_next_build_fetch_signal import compare as compare_next_build_fetch

            passed = compare_next_build_fetch(rows, reference, contract)
        elif suite == "build-publication-transfer-encoding":
            from benchmarks.rsi_publication_transfer_encoding import compare as compare_publication_transfer

            passed = compare_publication_transfer(rows, reference, contract)
        elif suite == "route-publication-quality-gate":
            from benchmarks.rsi_route_publication_gate import compare as compare_route_publication

            passed = compare_route_publication(rows, reference, contract)
        elif suite == "next-publication-preflight":
            from benchmarks.rsi_next_publication_preflight import compare as compare_next_preflight

            passed = compare_next_preflight(rows, reference, contract)
        elif suite == "shard-manifest-revalidation":
            from benchmarks.rsi_shard_manifest_revalidation import compare as compare_shard_manifest

            passed = compare_shard_manifest(rows, reference, contract)
        elif suite == "shard-manifest-http-transport":
            from benchmarks.rsi_shard_transport import compare as compare_shard_transport

            passed = compare_shard_transport(rows, reference, contract)
        elif suite == "shard-manifest-delta":
            from benchmarks.rsi_shard_manifest_delta import compare as compare_manifest_delta

            passed = compare_manifest_delta(rows, reference, contract)
        elif suite == "daily-quota-window-bounds":
            from benchmarks.rsi_daily_quota_windows import compare as compare_daily_quota

            passed = compare_daily_quota(rows, reference, contract)
        elif suite == "daily-quota-unavoidable-operations":
            from benchmarks.rsi_daily_quota_unplaced import compare as compare_daily_shortfall

            passed = compare_daily_shortfall(rows, reference, contract)
        elif suite == "tanstack-visibility-freshness-tradeoffs":
            from benchmarks.rsi_tanstack_visibility import compare as compare_visibility

            passed = compare_visibility(rows, reference, contract)
        elif suite == "tanstack-background-polling-signal":
            from benchmarks.rsi_tanstack_background_detection import compare as compare_background_polling

            passed = compare_background_polling(rows, reference, contract)
        elif suite == "tanstack-shared-polling-wire-savings":
            from benchmarks.rsi_tanstack_shared_polling import compare as compare_tanstack

            passed = compare_tanstack(rows, reference, contract)
        elif suite == "skip-exact-settlement-cycle-reads":
            from benchmarks.rsi_exact_settlement_reads import compare as compare_exact_settlements

            passed = compare_exact_settlements(rows, reference, contract)
        elif suite == "skip-unchanged-cycle-writes":
            from benchmarks.rsi_unchanged_cycle_writes import compare as compare_cycle_writes

            passed = compare_cycle_writes(rows, reference, contract)
        elif suite == "route-lesson-coverage-packing":
            from benchmarks.rsi_route_context_allocation import compare as compare_route_context

            passed = compare_route_context(rows, reference, contract)
        elif suite == "bill-change-attribution":
            from benchmarks.rsi_bill_change import compare as compare_bill_change

            passed = compare_bill_change(rows, reference, contract)
        elif suite == "aligned-usage-replay":
            from benchmarks.rsi_aligned_usage_replay import compare as compare_aligned_usage

            passed = compare_aligned_usage(rows, reference, contract)
        elif suite == "node-invariant-import-conditions":
            from benchmarks.rsi_node_invariant_conditions import compare as compare_node_conditions

            passed = compare_node_conditions(rows, reference, contract)
        elif suite == "durable-object-paired-duration-bounds":
            from benchmarks.rsi_durable_paired_duration import compare as compare_durable_paired_duration

            passed = compare_durable_paired_duration(rows, reference, contract)
        elif suite == "defer-audit-history-until-valid-report":
            passed = (all(dict(row, git=reference[name]["git"]) == reference[name] for name, row in rows.items())
                      and all(rows[name]["git"] == reference[name]["git"] for name in contract["preserve"])
                      and all(not rows[name]["git"] and reference[name]["git"]
                              and set(rows[name]["outcome"]["issues"].values()) == {issue}
                              for name, issue in contract["early_failures"].items()))
        elif suite == "shared-verified-worktree-pin-reads":
            clean, previous = rows["clean"], reference["clean"]
            changed, old_changed = rows["already-changed"], reference["already-changed"]
            mutation = rows["changes-after-first-read"]
            passed = (clean["audit"] == previous["audit"] and clean["audit"]["pass_"] is True
                      and clean["reads"] <= previous["reads"] - contract["minimum_reads_saved"]
                      and clean["capped_bytes"] < previous["capped_bytes"] and clean["shared_reads"] == 2
                      and changed["audit"] == old_changed["audit"] and changed["affected_failed"] == changed["affected_checked"]
                      and mutation["audit"] == changed["audit"] and mutation["affected_failed"] == mutation["affected_checked"]
                      and reference["changes-after-first-read"]["affected_failed"] < mutation["affected_failed"]
                      and all(rows[name] == reference[name] for name in ("quick", "small"))
                      and reference["snapshot"] is None and rows["snapshot"] == [True, True, False, True, False])
        elif suite == "conserved-outcome-ratio-bounds":
            passed = (all(rows[name] == [reference[name][0], expected, expected] and reference[name][1:] == [expected, None]
                          for name, expected in contract["expected"].items())
                      and rows["seeded"] == dict(reference["seeded"], checked=contract["trials"])
                      and rows["seeded"]["cases"] == contract["trials"]
                      and rows["seeded"]["resolved"] >= contract["minimum_resolved"])
        elif suite == "bounded-positive-denominator-policy":
            passed = (all(rows[name] == expected for name, expected in contract["expected"].items())
                      and all(rows[name] == reference[name] for name in contract["unchanged"])
                      and all(reference[name] == ["unknown", None, None] for name in contract["new"])
                      and rows["seeded"] == dict(reference["seeded"], matched=contract["trials"], known=reference["seeded"]["possible"])
                      and reference["seeded"]["known"] == 0 and rows["seeded"]["known"] >= contract["minimum_resolved"])
        elif suite == "bounded-measured-unit-policy":
            passed = (all(rows[name] == target for name, target in contract["expected"].items())
                      and all(rows[name] == reference[name] for name in contract["unchanged"])
                      and reference["pass"] == "invalid" and reference["cli"] == [2, None]
                      and rows["seeded"] == dict(reference["seeded"], exact=contract["trials"], invalid=0)
                      and reference["seeded"]["invalid"] == contract["trials"])
        elif suite == "cumulative-outcome-counter-import":
            passed = rows == contract["expected"] and all(value is None for value in reference.values())
        elif suite == "cumulative-outcome-telemetry":
            passed = all(dict(row, after=None) == reference[name] for name, row in rows.items())
            for name, expected in contract["expected"].items():
                after = rows[name]["after"]
                passed &= [after["counts"], after["complete"], after["conflicts"]] == expected
            seeded = rows["seeded"]
            passed &= (rows["warm"]["after"]["bytes"] < rows["warm"]["before"]["bytes"]
                       and rows["sparse"]["after"]["bytes"] > rows["sparse"]["before"]["bytes"]
                       and seeded["cases"] == seeded["after"]["exact"] == contract["trials"]
                       and seeded["after"]["exact"] - seeded["before"]["exact"] >= contract["minimum_recovered"]
                       and seeded["after"]["bytes"] < seeded["before"]["bytes"])
        elif suite == "r2-response-failure-handoff":
            passed = (rows["legacy"] == reference["legacy"] and all(reference[name] == "invalid" and rows[name] == expected
                      for name, expected in contract["expected"].items()))
        elif suite == "r2-hidden-failure-charge-evidence":
            passed = (all(dict(row, floor=None) == reference[name] and row["floor"]["lower_sound"] == row["cases"]
                          for name, row in rows.items()) and all(
                rows[name]["floor"]["examples"] == [expected] for name, expected in contract["expected"].items())
                and rows["seeded"]["cases"] == contract["trials"]
                and rows["seeded"]["access_logs_missed"] > rows["seeded"]["floor"]["resolved"] >= contract["minimum_resolved"])
        elif suite == "r2-partial-data-access-evidence":
            passed = (rows["adaptive-baseline"] == reference["adaptive-baseline"] and all(
                old is None and rows[name] == contract["expected"][name]
                for name, old in reference.items() if name != "adaptive-baseline"))
        elif suite == "cloudflare-r2-boto3-endpoint-evidence":
            passed = True
            for case, row in rows.items():
                old = reference[case]
                if case in contract["positive"]:
                    old = dict(old, providers=["cloudflare-r2"], graph_edge=True,
                               evidence=[dict(path="storage.py", line=2, kind="s3-endpoint")])
                passed &= row == old and row["private"] is True and row["counts"] == [2, 2]
        elif suite == "cloudflare-r2-sdk-endpoint-evidence":
            passed = reference["standard"]["providers"] == ["object-storage"]
            for name, row in rows.items():
                old = reference[name]
                line = contract["expected"].get(name)
                if line is not None:
                    signals = [dict(path="client.ts", line=line, kind="s3-endpoint"), *old["signals"]]
                    old = dict(old, signals=signals, graph_edge=True,
                               providers=sorted(set(old["providers"]) | {"cloudflare-r2"}))
                passed &= row == old and row["private"] is True
        elif suite == "provider-reference-progressive-paths":
            passed = all(row["digest"] == reference[name]["digest"] and reference[name]["external"] is None
                         and row["body_retained"] is True
                         and row["tokens"] * 100 <= reference[name]["tokens"] * contract["max_percent"]
                         and (name == "overview" or row["external"] == contract["paths"][name])
                         for name, row in rows.items())
        elif suite == "compact-context-cli-json":
            passed = True
            for name, row in rows.items():
                default, compact = row["default"], row["compact"]
                passed &= (default == reference[name]["default"] and reference[name]["compact"] is None
                           and compact["payload"] == default["payload"] and compact["lines"] == 1
                           and compact["bytes"] < default["bytes"] and all(
                               compact["tokens"][encoder] * 100 <= default["tokens"][encoder] * contract["maximum_token_percent"]
                               for encoder in contract["encodings"]))
        elif suite == "token-usage-partition-handoff":
            passed = (rows == contract["expected"] and all(
                old is None for name, old in reference.items() if name != "handoff")
                and reference["handoff"] == dict(before=rows["handoff"]["before"], after=None))
        elif suite == "reviewed-usage-partition-quotes":
            passed = (rows == contract["expected"] and rows["ordinary"] == reference["ordinary"]
                      and reference["within"] == reference["ordinary"] and reference["cli"][0] == 1
                      and reference["threshold"] == "available")
        elif suite == "conserved-linear-usage-charges":
            passed = all(len(cases) == len(reference[name]) and all(
                row["actual"] == row["target"] and dict(row, actual=None) == old
                for row, old in zip(cases, reference[name])) for name, cases in rows.items())
            seeded = rows["seeded"]
            passed &= (len(seeded) == contract["trials"] and all(
                rows[name][0]["actual"] == target for name, target in contract["expected"].items()) and sum(
                row["box"][2] == "uncertain" and row["actual"][2] != "uncertain" for row in seeded
            ) >= contract["minimum_resolved"])
        elif suite == "bounded-exact-queue-search":
            passed = all(len(cases) == len(reference[name]) and all(
                candidate["exact"] is True and candidate["digest"] == old["digest"] and old["branches"] == 0
                for candidate, old in zip(cases, reference[name])) for name, cases in rows.items())
            for name in contract["improve"]:
                candidate, old = rows[name][0], reference[name][0]
                passed &= (candidate["groups"] == 0
                           and 0 < candidate["branches"] * 100 <= old["groups"] * contract["max_fraction"])
            passed &= (len(rows["seeded"]) == contract["trials"] and all(
                rows[name][0]["groups"] == reference[name][0]["groups"] and rows[name][0]["branches"] == 0
                for name in contract["keep"]) and
                sum(row["groups"] + row["branches"] for row in rows["seeded"])
                < sum(row["groups"] for row in reference["seeded"]))
        elif suite == "next-image-import-evidence":
            passed = all(rows[name]["imports"] == ([dict(path="entry.tsx", line=line) for line in lines] or None)
                         and rows[name]["omitted"] == 0 for name, lines in contract["expected"].items())
            capped = rows["cap"]
            passed &= (capped["imports"] == [dict(path=f"src{index:03d}.tsx", line=1) for index in range(64)]
                       and capped["omitted"] == 3 and all(
                           dict(row, imports=None, omitted=0) == reference[name] and row["private"] is True
                           for name, row in rows.items()))
        elif suite == "prepared-robust-reading-plan":
            passed = all(rows[name]["original"] == reference[name]["original"] and reference[name]["prepared"] is None
                         and rows[name]["prepared"]["plan"] == rows[name]["original"]["plan"]
                         and rows[name]["prepared"]["curves"] <= rows[name]["original"]["curves"]
                         and rows[name]["prepared"]["quotes"] == 1 for name in contract["named"])
            original, candidate = (rows["seeded"][arm] for arm in ("original", "prepared"))
            passed &= (original == reference["seeded"]["original"] and reference["seeded"]["prepared"] is None
                       and candidate["cases"] == candidate["matched"] == candidate["same_outcome"] == candidate["candidate_quotes"] == contract["trials"]
                       and candidate["targets"] == original["targets"] and candidate["worse"] == 0
                       and original["candidate_quotes"] - candidate["candidate_quotes"] >= contract["minimum_removed"]
                       and rows["irrelevant-cheap"]["prepared"]["curves"] < rows["irrelevant-cheap"]["original"]["curves"])
        elif suite == "robust-budget-reading-order":
            passed = all(rows[name]["proposed"]["plan"] == rows[name]["reference"]["plan"]
                         and reference[name]["proposed"] is None
                         and all(rows[name][key] == reference[name][key] for key in ("cheapest", "robust", "weighted", "reference"))
                         and rows[name]["robust"]["outcomes"] == rows[name]["cheapest"]["outcomes"]
                         for name in contract["named"])
            shift, unseen = rows["shifted-demand"], rows["unseen-branch"]
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (shift["robust"]["weighted_effort"] == shift["cheapest"]["weighted_effort"] < shift["weighted"]["weighted_effort"]
                       and unseen["robust"]["weighted_effort"] > unseen["cheapest"]["weighted_effort"]
                       and seed["cases"] == seed["matched"] == seed["same_outcome"] == old["cases"] == contract["trials"]
                       and all(seed[key] == old[key] for key in ("targets", "improved", "worse", "shifted_heuristic_harm", "oracle_quotes"))
                       and seed["worse"] == 0 and seed["improved"] >= contract["minimum_improved"]
                       and 0 < seed["candidate_quotes"] * 100 <= seed["oracle_quotes"] * contract["maximum_quote_percent"])
        elif suite == "budget-reading-value-order":
            passed = all(rows[name]["proposed"] == rows[name]["reference"] == reference[name]["reference"]
                         and reference[name]["proposed"] is None
                         and all(rows[name][key] == reference[name][key] for key in ("cheapest", "ranked"))
                         and rows[name]["ranked"]["outcomes"] == rows[name]["cheapest"]["outcomes"]
                         for name in contract["named"])
            for name in ("seeded", "shifted"):
                row, old = rows[name], reference[name]
                passed &= (row["cases"] == row["outcome_match"] == row["matched"] == old["cases"] == contract["trials"]
                           and all(row[key] == old[key] for key in ("cheaper", "dearer", "actionable", "outcome_match",
                                                                   "baseline_effort", "ranked_effort", "targets")))
            seed, shifted = rows["seeded"], rows["shifted"]
            adverse = rows["shifted-demand"]
            passed &= (rows["irrelevant-cheap"]["proposed"]["chosen"] == "team/b"
                       and adverse["ranked"]["weighted_effort"] > adverse["cheapest"]["weighted_effort"]
                       and rows["no-single-reading"]["proposed"]["chosen"] is None
                       and seed["cheaper"] >= contract["minimum_cheaper"]
                       and shifted["dearer"] >= contract["minimum_dearer"]
                       and seed["ranked_effort"] < seed["baseline_effort"])
        elif suite == "prepared-budget-reading-thresholds":
            passed = all(rows[name]["reference"] == rows[name]["prepared"]["thresholds"] == rows[name]["legacy"]["thresholds"]
                         and rows[name]["prepared"]["quotes"] == 1 and reference[name]["prepared"] is None
                         and rows[name]["reference"] == reference[name]["reference"]
                         and rows[name]["legacy"] == reference[name]["legacy"] for name in contract["named"])
            seed, old = rows["seeded"], reference["seeded"]
            row = seed["prepared"]
            passed &= (0 < rows["large"]["prepared"]["points"] <= contract["large_point_limit"]
                       and seed["legacy"] == old["legacy"] and old["prepared"] is None
                       and row["cases"] == row["matched"] == row["quotes"] == contract["trials"]
                       and row["targets"] == seed["legacy"]["targets"]
                       and seed["legacy"]["quotes"] - row["quotes"] >= contract["minimum_quote_saving"])
        elif suite == "budget-observation-threshold-search":
            passed = all(rows[name]["reference"] == rows[name]["proposed"]["thresholds"] == reference[name]["reference"]
                         and reference[name]["proposed"] is None and rows[name]["scan_calls"] == reference[name]["scan_calls"]
                         for name in contract["named"])
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (rows["both-thresholds"]["proposed"]["thresholds"] == {"within_through": 14, "above_from": 15}
                       and rows["already-over"]["proposed"]["quotes"] == rows["already-within"]["proposed"]["quotes"] == 1
                       and 0 < rows["large"]["proposed"]["quotes"] <= contract["large_quote_limit"]
                       and seed["cases"] == seed["matched"] == old["cases"] == contract["trials"]
                       and seed["targets"] == old["targets"] and seed["brute_calls"] == old["brute_calls"]
                       and 0 < seed["quotes"] * 100 <= seed["brute_calls"] * contract["maximum_scan_percent"]
                       and seed["saved"] >= contract["minimum_cheaper"])
        elif suite == "usage-bound-budget-cli-gate":
            passed = all(rows[name]["advisory"] == reference[name]["advisory"]
                         and rows[name]["advisory"]["code"] == expected[0]
                         and rows[name]["enforce"]["code"] == expected[1]
                         and rows[name]["enforce"]["status"] == expected[2]
                         and reference[name]["enforce"]["code"] == 2
                         and (rows[name]["enforce"]["digest"] == rows[name]["advisory"]["digest"] is not None
                              if expected[1] != 2 else rows[name]["enforce"]["digest"] is None)
                         for name, expected in contract["expected"].items())
            passed &= rows["missing-budget"]["enforce"]["missing_budget_message"] is True
        elif suite == "inactive-credit-pool-screening":
            passed = all(rows[name] == dict(default=reference[name]["default"], reasons=expected[0],
                                            inactive=expected[1], quote_calls=0)
                         and reference[name]["inactive"] is None for name, expected in contract["expected"].items())
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (seed["cases"] == seed["exact"] == old["cases"] == old["prior"] == contract["trials"]
                       and seed["targets"] == old["targets"] and seed["wrong"] == 0
                       and seed["inactive"] >= contract["minimum_inactive"])
        elif suite == "inactive-tariff-pair-pruning":
            passed = all(rows[name] == dict(original=reference[name]["original"], pruned=expected[0],
                                            inactive_meters=expected[1], quote_calls=0)
                         and reference[name]["pruned"] is None for name, expected in contract["expected"].items())
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (seed["cases"] == seed["matches"] == old["cases"] == contract["trials"]
                       and seed["targets"] == old["targets"] and seed["false_pruned"] == 0
                       and seed["removed"] >= contract["minimum_removed"])
        elif suite == "structural-financial-pair-screening":
            passed = all(rows[name] == expected and reference[name] is None for name, expected in contract["expected"].items())
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (seed["cases"] == seed["matched"] == contract["trials"] == old["cases"]
                       and seed["lexical_misses"] == old["lexical_misses"] == contract["trials"]
                       and seed["targets"] == old["targets"])
        elif suite == "repeated-window-service-coverage":
            passed = all(rows[name]["proposed"] == reference[name]["expected"] == rows[name]["expected"]
                         and reference[name]["proposed"] is None
                         and all(rows[name][key] == reference[name][key] for key in ("base", "rotating"))
                         for name in contract["named"])
            stable, adverse = rows["persistent-contention"], rows["follower-cost"]
            seed, old = rows["seeded"], reference["seeded"]
            mandatory = rows["mandatory-before-rotation"]
            passed &= (stable["proposed"]["arm"] == "rotating" and stable["proposed"]["outcome"]["minimum"] == 4
                       and stable["base"]["minimum"] == 0 and stable["proposed"]["outcome"]["completed"] == stable["base"]["completed"]
                       and adverse["rotating"]["completed"] < adverse["base"]["completed"] and adverse["proposed"]["arm"] == "fifo"
                       and mandatory["proposed"]["outcome"]["mandatory"] == mandatory["base"]["mandatory"]
                       and seed["cases"] == seed["matched"] == old["cases"] == contract["trials"]
                       and all(seed[key] == old[key] for key in ("accepted", "broader_raw", "adverse", "digest"))
                       and seed["accepted"] >= contract["minimum_selected"] and seed["adverse"] >= contract["minimum_adverse"])
        elif suite == "bounded-batch-service-coverage":
            passed = all(rows[name]["proposed"] == rows[name]["expected"] == reference[name]["expected"]
                         and rows[name]["baselines"] == reference[name]["baselines"]
                         and reference[name]["proposed"] is None and reference[name]["observed"] is None
                         and rows[name]["observed"] is (None if rows[name]["proposed"] is None else True)
                         for name in contract["named"])
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (rows["broadens"]["proposed"]["served"] == 3 > rows["broadens"]["baselines"]["fifo"]["served"]
                       and rows["throughput-tradeoff"]["proposed"]["policy"] == "fifo"
                       and rows["mandatory"]["proposed"]["mandatory"] == [8, 9]
                       and rows["mandatory-impossible"]["proposed"] is None
                       and rows["resource-balanced"]["proposed"]["policy"] == "dominant"
                       and seed["cases"] == seed["matched"] == contract["trials"] == old["cases"]
                       and all(seed[key] == old[key] for key in ("targets", "improved_coverage", "retained_completions",
                                                                "alternate_loses_work", "mandatory_impossible", "dominant_wins"))
                       and seed["retained_completions"] == seed["cases"] - seed["mandatory_impossible"]
                       and seed["improved_coverage"] >= contract["minimum_broader"]
                       and seed["alternate_loses_work"] >= contract["minimum_adverse"]
                       and seed["dominant_wins"] >= contract["minimum_dominant"])
        elif suite == "monotone-usage-charge-bounds":
            passed = all(rows[name] == expected and reference[name] is None
                         for name, expected in contract["expected"].items())
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (seed["cases"] == seed["matched"] == old["cases"] == contract["trials"]
                       and all(seed[key] == old[key] for key in ("above", "within", "targets"))
                       and seed["above"] >= contract["minimum_above"] and seed["within"] >= contract["minimum_within"])
        elif suite == "bounded-worktree-pin-reads":
            passed = True
            for name, expected in contract["expected_issues"].items():
                row, old = rows[name], reference[name]
                reads, before = row["reads"], old["reads"]
                passed &= (row["result"] == old["result"] and row["result"]["issues"] == expected
                           and reads["nonexact"] == reads["unbounded"] == 0 and reads["opens"] == before["opens"]
                           and row["focus_bytes"] == old["focus_bytes"] and row["full_fixture_bytes"] == old["full_fixture_bytes"])
                if name in contract["extended"]:
                    passed &= (reads["changed_bytes"] == row["focus_bytes"] + 1 < before["changed_bytes"]
                               and before["changed_bytes"] == old["full_fixture_bytes"])
                else:
                    passed &= reads["delivered"] == before["delivered"]
            passed &= (rows["quick"] == reference["quick"] and rows["full"]["result"]["checked"] >= contract["minimum_decisions"]
                       and reference["full"]["reads"]["unbounded"] == reference["full"]["reads"]["opens"] > 0)
        elif suite == "single-read-pinned-protocol":
            passed = all(rows[name]["result"] == reference[name]["result"]
                         and rows[name]["result"]["issues"] == issues
                         and rows[name]["tracked_protocols"] == reference[name]["tracked_protocols"]
                         for name, issues in contract["expected_issues"].items())
            passed &= (all(rows[name] == reference[name] for name in ("quick", "changed-worktree"))
                       and rows["quick"]["reads"] == dict(opens=0, bytes=0)
                       and rows["changed-worktree"]["reads"]["opens"] == 1
                       and rows["full"]["result"]["checked"] >= contract["minimum_decisions"]
                       and all(rows[name]["reads"]["opens"] == rows[name]["result"]["checked"]
                               and rows[name]["reads"]["opens"] * 2 == reference[name]["reads"]["opens"]
                               and rows[name]["reads"]["bytes"] * 2 == reference[name]["reads"]["bytes"]
                               for name in ("full", "single")))
        elif suite == "bounded-finding-topic-diversity":
            passed = all(rows[name] == dict(tags=expected[0], selected=expected[1], visited=expected[2])
                         for name, expected in contract["expected"].items())
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (rows["exact-cap"] == dict(rows["repeat"], selected=[])
                       and rows["common-prefix"] == reference["common-prefix"] and rows["empty"] == reference["empty"]
                       and reference["repeat"]["selected"] == ["bb-cache"]
                       and seed["cases"] == seed["matched"] == seed["selected_match"] == contract["trials"] == old["cases"]
                       and seed["targets"] == old["targets"] and seed["max_visited"] == 64 and old["max_visited"] == 8
                       and seed["selected_match"] - old["selected_match"] >= contract["minimum_new"])
        elif suite == "guided-vercel-image-context":
            passed = (rows == contract["expected"] and all(rows[name] == reference[name] for name in contract["unchanged"])
                      and reference["native"] == [["vercel"], ["general-vercel"]])
        elif suite == "unpriced-image-width-frontier":
            passed = all(rows[name]["actual"] == rows[name]["oracle"] == reference[name]["oracle"]
                         and reference[name]["actual"] is None for name in contract["named"])
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (len(rows["unpriced"]["actual"]["frontier"]) == 2
                       and rows["unpriced"]["actual"]["selected"] is None
                       and rows["priced"]["actual"]["selected"]["widths"] == [320, 640]
                       and rows["free-delivery"]["actual"]["selected"]["widths"] == [640]
                       and seed["trials"] == seed["exact"] == contract["trials"] == old["trials"]
                       and seed["targets"] == old["targets"] and seed["diverse"] == old["diverse"] >= contract["minimum_diverse"])
        elif suite == "matched-image-width-economics":
            passed = True
            for name, expected in contract["expected"].items():
                row, old = rows[name], reference[name]
                passed &= (row["candidate"] == row["target"] and old["candidate"] is None
                           and all(row[field] == old[field] for field in ("full", "target", "transform_only"))
                           and (row["candidate"]["menu"] if row["candidate"] else None) == expected)
            for name in ("seeded", "seeded-feasible"):
                seed, old = rows[name], reference[name]
                passed &= (seed["cases"] == seed["matched"] == contract["trials"] == old["cases"]
                           and all(seed[key] == old[key] for key in ("cheaper", "missed_by_transform_only", "unavailable", "targets")))
            popular = rows["popular-small"]
            seed = rows["seeded-feasible"]
            passed &= (popular["transform_only"]["variants"] < popular["candidate"]["variants"]
                       and number(popular["transform_only"]["charge"]) > number(popular["candidate"]["charge"])
                       and seed["cheaper"] >= contract["minimum_cheaper"]
                       and seed["missed_by_transform_only"] >= contract["minimum_missed"]
                       and rows["seeded"]["unavailable"] >= contract["minimum_unavailable"])
        elif suite == "vercel-flat-cdn-capacity":
            passed = all(rows[name] == dict(requests_only=reference[name]["requests_only"], assessed=expected)
                         and reference[name]["assessed"] is None for name, expected in contract["expected"].items())
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (rows["sources"] == contract["sources"] and reference["sources"] is None
                       and seed["cases"] == seed["matched"] == contract["trials"] == old["cases"]
                       and seed["reference_digest"] == old["reference_digest"]
                       and seed["request_only_misses"] == old["request_only_misses"] >= contract["minimum_misses"])
        elif suite == "vercel-image-declaration-evidence":
            stable = ("scanned", "brief_reads", "private", "unaffected_report", "crons")
            passed = all(rows[name]["settings"] == expected and rows[name]["omitted"] == reference[name]["omitted"] == 0
                         and reference[name]["settings"] is None and rows[name]["private"] is True
                         and all(rows[name][field] == reference[name][field] for field in stable)
                         for name, expected in contract["expected"].items())
            large, old = rows["report-cap"], reference["report-cap"]
            passed &= (len(large["settings"]) == contract["cap"] and large["omitted"] == 68 - contract["cap"]
                       and old["settings"] is None and old["omitted"] == 0 and large["private"] is True
                       and all(large[field] == old[field] for field in stable))
        elif suite == "vercel-image-observability-evidence":
            billed = ["image_cache_reads", "image_cache_writes", "image_transformations"]
            passed = (rows["legacy"] == reference["legacy"] and rows["legacy"]["image"] is None
                      and reference["image-only"] == "invalid" and reference["mixed"]["image"] is None)
            for name, expected in contract["expected"].items():
                if expected == "invalid":
                    passed &= rows[name] == "invalid"
                else:
                    summary = dict(kind="observability", coverage="partial", metrics=expected[1], billed_unknown=billed)
                    passed &= rows[name] == dict(usage=expected[0], image=summary, coverage="partial", private=True)
        elif suite == "vercel-image-optimization-tariff":
            meters = ["image_cache_reads", "image_cache_writes", "image_transformations"]
            current, previous = rows["catalog"], reference["catalog"]
            passed = (all(rows[name] == expected and reference[name][0] is None
                          and set(reference[name][3]) == {f"web/{meter}" for meter in meters}
                          for name, expected in contract["expected"].items())
                      and current["revision"] != previous["revision"]
                      and all(not previous[plan]["available"] and current[plan]["available"] == meters
                              and current[plan]["prior_rates"] == previous[plan]["prior_rates"]
                              and current[plan]["retrieved"] == "2026-12-03"
                              and current[plan]["sources"] == [*previous[plan]["sources"], *contract["sources"][plan]]
                              for plan in ("hobby", "pro")))
        elif suite == "drain-spool-file-footprint":
            passed = all(rows[name]["verified"] is True and rows[name]["profile"]["quality"] is True
                         and reference[name]["files"] is None and rows[name]["profile"] == reference[name]["profile"]
                         for name in contract["named"])
            for name in contract["named"]:
                left, right = rows[name]["files"]
                passed &= left["checkpoint_pages"] == right["checkpoint_pages"] and left["samples"] == right["samples"]
                for file in (left, right):
                    passed &= (file["page_bytes"] == 4096 and file["samples"] > 0
                               and file["combined_peak"] >= max(file["database_after_close"], file["wal_peak"]) > 0
                               and file["database_after_close"] % file["page_bytes"] == 0 and file["wal_peak"] >= 32
                               and (file["wal_peak"] - 32) % (file["page_bytes"] + 24) == 0)
            small, single = rows["small-dual"], rows["one-sink"]
            default, frequent = rows["dual-default"]["files"], rows["dual-frequent"]["files"]
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (small["profile"]["retained"][0] > small["profile"]["retained"][1]
                       and small["files"][0]["database_after_close"] == small["files"][1]["database_after_close"]
                       and single["profile"]["retained"][0] == single["profile"]["retained"][1]
                       and single["files"][0]["combined_peak"] > single["files"][1]["combined_peak"]
                       and frequent[0]["combined_peak"] < default[1]["combined_peak"]
                       and rows["dual-default"]["profile"] == rows["dual-frequent"]["profile"] == rows["dual-append"]["profile"]
                       and rows["capacity-receipt-loss"]["profile"]["blocked"] > 0
                       and rows["capacity-receipt-loss"]["profile"]["reopened"] == 2
                       and seed["cases"] == seed["aligned"] == seed["decreases"] + seed["increases"] + seed["ties"] == contract["trials"]
                       and seed["reference_digest"] == old["reference_digest"]
                       and contract["minimum_decreases"] <= seed["decreases"] <= seed["cases"]
                       and contract["minimum_logical_ties"] <= seed["logical_tie_only"] <= seed["cases"])
        elif suite == "shared-drain-spool-retention":
            storage_fields = {"peak_bytes", "retained_bytes"}
            passed = all(rows[name]["control"] == reference[name]["control"]
                         and reference[name]["candidate"] is None
                         and rows[name]["control"]["complete"] is True
                         and set(rows[name]["control"]) == set(rows[name]["candidate"])
                         and all(rows[name]["control"][key] == rows[name]["candidate"][key]
                                 for key in rows[name]["control"] if key not in storage_fields)
                         for name in contract["named"])
            single, dual, receipt = (rows[name] for name in ("single-outage", "dual-outage", "receipt-loss"))
            seed, old = rows["seeded"], reference["seeded"]
            passed &= (single["candidate"]["retained_bytes"] == single["control"]["retained_bytes"]
                       and 2 * dual["candidate"]["retained_bytes"] == dual["control"]["retained_bytes"]
                       and rows["capacity"]["candidate"]["blocked"] > 0 and receipt["candidate"]["reopened"] == 2
                       and receipt["candidate"]["attempted"]["a"] > receipt["candidate"]["delivered"]["a"]
                       and seed["cases"] == seed["matched"] == seed["retained_less"] + seed["retention_ties"] == contract["trials"]
                       and all(seed[key] == old[key] for key in ("reference_digest", "gated", "restarts"))
                       and seed["retained_less"] >= contract["minimum_reductions"]
                       and seed["retention_ties"] >= contract["minimum_ties"])
        elif suite == "constrained-queue-pace-selection":
            passed = all(rows[name]["candidate"] == rows[name]["reference"]
                         and reference[name]["candidate"] is None
                         and all(rows[name][key] == reference[name][key] for key in ("reference", "baseline", "tail_rejected"))
                         for name in contract["named"])
            seeded, old = rows["seeded"], reference["seeded"]
            passed &= (rows["idle"]["candidate"]["selected"] == ["fixed", 8]
                       and rows["tight-burst"]["candidate"]["selected"][0] == "backoff"
                       and rows["outage-impossible"]["candidate"]["selected"] is None
                       and rows["hard-tail"]["tail_rejected"] > 0
                       and rows["restart-burst"]["candidate"]["selected"] is not None
                       and seeded["cases"] == seeded["matched"] == contract["trials"]
                       and all(seeded[key] == old[key] for key in ("reference_digest", "unreachable", "hard_tail"))
                       and contract["minimum_fewer"] <= seeded["fewer"] <= seeded["cases"] - seeded["unreachable"]
                       and contract["minimum_unreachable"] <= seeded["unreachable"] <= seeded["cases"])
        elif suite == "bounded-empty-queue-polling":
            passed = all(rows[name]["adaptive"] == rows[name]["reference"] and rows[name]["adaptive"]["same"] is True
                         and reference[name]["adaptive"] is None
                         and all(rows[name][key] == reference[name][key] for key in ("reference", "fast", "slow"))
                         for name in contract["named"])
            idle, burst, seeded, old = rows["idle"], rows["burst"], rows["seeded"], reference["seeded"]
            passed &= (idle["slow"]["empty"] <= idle["adaptive"]["empty"] < idle["fast"]["empty"]
                       and burst["adaptive"]["p95"] < burst["slow"]["p95"]
                       and seeded["cases"] == seeded["matched"] == contract["trials"]
                       and seeded["targets"] == old["targets"]
                       and contract["minimum_fewer"] <= seeded["fewer_fast"] <= seeded["cases"]
                       and contract["minimum_latency_tradeoffs"] <= seeded["worse_fast"] <= seeded["cases"])
        elif suite == "bounded-serialized-lesson-context":
            passed = True
            for name, expected in contract["expected"].items():
                row = rows[name]
                if isinstance(expected, str):
                    passed &= row.get("error") == expected
                else:
                    passed &= ([row["ids"], row["routes"]] == expected
                               and (row["budget"] is None or row["bytes"] <= row["budget"]))
            row, old = rows["seeded"], reference["seeded"]
            passed &= (rows["ordinary"] == reference["ordinary"] and rows["ordinary"]["serializations"] == 0
                       and rows["unicode-exact"]["bytes"] == rows["unicode-exact"]["budget"]
                       and row["cases"] == row["exact"] == row["bounded"] == contract["trials"]
                       and row["targets"] == old["targets"] and contract["minimum_fewer"] <= row["fewer"] <= row["cases"])
        elif suite == "site-relevant-price-provenance":
            passed = all(rows[name]["accepted"] is expected
                         and reference[name]["accepted"] is contract["baseline"][name]
                         and rows[name]["runnable"] == reference[name]["runnable"]
                         for name, expected in contract["expected"].items())
        elif suite == "cloudflare-queue-action-attribution":
            passed = rows["ordinary"] == reference["ordinary"]
            for name, expected in contract["expected"].items():
                row = rows[name]
                passed &= row["private"] is True
                if isinstance(expected, str):
                    passed &= row.get("error") == expected
                elif expected is None:
                    passed &= row["unchanged"] is True and row["result"] is None
                else:
                    result = row["result"]
                    statuses = [[status, number(subtotal) if subtotal is not None else None,
                                 number(change, signed=True) if change is not None else None]
                                for status, subtotal, change in result["statuses"]]
                    passed &= (row["unchanged"] is True and "error" in reference[name]
                               and dict(result, statuses=statuses) == expected)
        elif suite == "cloudflare-queue-analytics-evidence":
            passed = True
            for name, expected in contract["expected"].items():
                row = rows[name]
                passed &= reference[name] is None and row["private"] is True
                if isinstance(expected, str):
                    passed &= row.get("error") == expected
                else:
                    passed &= (row["samples"] == expected and row["units"] == ["count", "bytes"]
                               and row["invoices"] == contract["invoice"]
                               and row["coverage"] == "partial" and row["sampling"] == "adaptive")
        elif suite == "wrangler-queue-declaration-evidence":
            passed = True
            for name, expected in contract["expected"].items():
                row, old = rows[name], reference[name]
                paths = expected["paths"] if expected else []
                providers = [dict(path=path, kind="queue-declaration", line=1) for path in paths] or None
                passed &= (old["detail"] is None and row["detail"] == (expected["detail"] if expected else None)
                           and row["omitted"] == (expected.get("omitted") if expected else None)
                           and row["provider"] == providers and row["brief"] is bool(expected)
                           and row["meters"] == (contract["meters"] if expected else [])
                           and row["selected"] == (expected.get("selected", ["d-queue"]) if expected else old["selected"])
                           and row["reads"] == old["reads"] and row["existing"] == old["existing"]
                           and row["private"] is True)
        elif suite == "guided-metered-product-lesson-scope":
            passed = True
            for name, expected in contract["expected"].items():
                row = rows[name]
                if isinstance(expected, dict):
                    passed &= row == expected and "error" not in reference[name]
                else:
                    passed &= [row["ids"], row["topics"], row["trace"]] == expected
            passed &= (all(rows[name] == reference[name] for name in contract["unchanged"])
                       and all(rows[name]["bytes"] * 2 < reference[name]["bytes"] for name in contract["less_context"])
                       and all(rows[name]["ids"] != reference[name]["ids"] for name in contract["better"]))
        elif suite == "supabase-drain-fanout-total-cost":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(rows[name]["combined"] == value and reference[name]["combined"] is None
                          and rows[name]["drain_only"] == reference[name]["drain_only"]
                          for name, value in contract["expected"].items())
                      and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"]
                      and row["reversals"] == old["reversals"] >= contract["minimum_reversals"])
        elif suite == "supabase-drain-packaged-cost":
            row, old = rows["catalog"], reference["catalog"]
            passed = (all(rows[name] == expected and reference[name] is None
                          for name, expected in contract["expected"].items())
                      and row["profile"]["retrieved"] == "2026-12-02"
                      and row["profile"]["sources"] == contract["sources"]
                      and old["profile"] is None and row["others"] == old["others"] and row["revision"] != old["revision"])
        elif suite == "queue-pointer-lifetime-contract":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(rows[name]["guarded"] == expected and reference[name]["guarded"] is None
                          and rows[name]["mutable"] == reference[name]["mutable"]
                          for name, expected in contract["expected"].items())
                      and row["cases"] == row["exact"] == contract["trials"] and old["exact"] == 0
                      and row["targets"] == old["targets"] and row["naive_violations"] == old["naive_violations"]
                      and row["naive_violations"] >= contract["minimum_violations"]
                      and contract["minimum_avoided_reads"] <= row["avoided_reads"] <= row["cases"])
        elif suite == "queue-payload-reference-total-cost":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(rows[name]["combined"] == expected and reference[name]["combined"] is None
                          and rows[name]["queue_only"] == reference[name]["queue_only"]
                          for name, expected in contract["expected"].items())
                      and rows["fresh"]["queue_only"] == rows["existing"]["queue_only"] == "-2.4"
                      and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"]
                      and row["misleading"] == old["misleading"] >= contract["minimum_misleading"])
        elif suite == "queue-durable-per-message-ack":
            passed = True
            for name, expected in contract["expected"].items():
                row, prior = rows[name], reference[name]
                whole, individual = row["whole"], row["individual"]
                passed &= (prior["individual"] is None and whole == prior["whole"]
                           and whole["completed"] is True and individual["completed"] is True
                           and individual["final_state"] == whole["final_state"]
                           and individual["invocations"] == whole["invocations"]
                           and [whole["billed_reads"], individual["billed_reads"], whole["queue_operations"],
                                individual["queue_operations"], whole["handler_calls"],
                                individual["handler_calls"]] == expected)
            row, old = rows["seeded"], reference["seeded"]
            passed &= (row["cases"] == row["matched"] == contract["trials"] and old["matched"] == 0
                       and row["targets"] == old["targets"]
                       and contract["minimum_reductions"] <= row["reduced"] <= row["cases"])
        elif suite == "queue-per-message-chunk-accounting":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(rows[name]["operations"] == expected and reference[name]["operations"] is None
                          and rows[name]["aggregate_average"] == reference[name]["aggregate_average"]
                          for name, expected in contract["expected"].items())
                      and rows["strict-distribution"]["aggregate_average"]
                      == rows["average-of-distribution"]["aggregate_average"]
                      and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"])
        elif suite == "cloudflare-queues-monthly-pricing":
            row, old = rows["catalog"], reference["catalog"]
            passed = (all(rows[name] == expected and reference[name] is None
                          for name, expected in contract["expected"].items())
                      and old["profile"] is None and row["others"] == old["others"]
                      and row["revision"] != old["revision"] and row["profile"]["retrieved"] == "2026-12-02"
                      and row["profile"]["sources"] == contract["sources"])
        elif suite == "measured-telemetry-quality-policy":
            passed = True
            for name, expected in contract["expected"].items():
                row, old = rows[name], reference[name]
                guarded = row["guarded"]
                passed &= (old["guarded"] is None and guarded["private"] is True
                           and row["basic"] == old["basic"] and row["byte_evidence"] == old["byte_evidence"]
                           and [row["basic"]["verdict"], guarded["verdict"], guarded["workload"],
                                guarded["outputs"]["diagnostics"]] == expected)
            passed &= (rows["safe"]["byte_evidence"] == [19437, 5353, 5353]
                       and rows["approval-head"]["basic"]["checks"] == rows["approval-head"]["guarded"]["checks"]
                       == ["pass", "exception"]
                       and rows["wrong-measurement-boundary"]["byte_evidence"][1] > 20000
                       and rows["wrong-measurement-boundary"]["byte_evidence"][2] < 20000)
        elif suite == "bounded-telemetry-snapshot-buffer":
            passed = True
            for name, expected in contract["expected"].items():
                row, old = rows[name], reference[name]
                result = row["result"]
                passed &= (old["result"] is None and result["match"] is True and result["peak"] <= row["limit"]
                           and [result["retained"], row["late"]] == expected
                           and all(row[key] == old[key] for key in ("stages", "required", "late", "limit")))
            seeded, old = rows["seeded"], reference["seeded"]
            passed &= (rows["isolation"] == contract["isolation"] and reference["isolation"] is None
                       and seeded["cases"] == seeded["matches"] == contract["trials"]
                       and seeded["incorrect_late"] == old["incorrect_late"] >= contract["minimum_wrong_late"]
                       and contract["minimum_savings"] <= seeded["avoided"] <= seeded["cases"])
        elif suite == "outcome-aware-optional-telemetry":
            passed = True
            for name, calls in contract["encoded_calls"].items():
                row, old = rows[name], reference[name]
                eager, head, new = (row[key] for key in ("eager", "head", "outcome"))
                passed &= (old["outcome"] is None and eager == old["eager"] and head == old["head"]
                           and new["rows"] == eager["rows"] and new["response"] == eager["response"]
                           and new["critical"] == eager["required"] and new["audit"] == eager["audit"]
                           and new["optional"] == eager["optional_target"] and new["bytes"] <= eager["bytes"]
                           and new["mandatory_digest"] == eager["mandatory_digest"]
                           and new["sampled_digest"] == eager["sampled_digest"]
                           and new["encoded_calls"] == calls == len(new["critical"]) + len(new["optional"]))
            sample, seeded, old = rows["mostly-healthy"], rows["seeded"], reference["seeded"]
            passed &= (all(rows[name]["outcome"]["records"] == rows[name]["eager"]["records"]
                           for name in contract["identical"])
                       and 100 * sample["outcome"]["bytes"] <= 50 * sample["eager"]["bytes"]
                       and sample["head"]["critical"] == [] and sample["outcome"]["critical"] == [1, 11]
                       and seeded["cases"] == seeded["verified"] == contract["trials"]
                       and seeded["controls"] == old["controls"]
                       and seeded["head_losses"] == old["head_losses"] >= contract["minimum_head_losses"]
                       and contract["minimum_reductions"] <= seeded["reductions"] <= seeded["cases"])
        elif suite == "wrangler-observability-declaration-evidence":
            passed = True
            for name, target in contract["expected"].items():
                row, old = rows[name], reference[name]
                provider = [dict(path=target["path"], line=1, kind="observability-settings")] if target else None
                passed &= (old["rows"] is None and row["rows"] == (target["rows"] if target else None)
                           and row["overflow"] == (contract["overflow"] if name == "capped" else None)
                           and row["private"] is True and row["reads"] == old["reads"] and row["prior"] == old["prior"]
                           and row["provider"] == provider and row["brief"] is bool(target)
                           and row["meters"] == (contract["meters"] if target else []))
        elif suite == "observability-retention-peak-replay":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(rows[name]["result"] == expected and reference[name]["result"] is None
                          and rows[name]["steady_approximation"] == reference[name]["steady_approximation"]
                          for name, expected in contract["expected"].items())
                      and rows["early"]["steady_approximation"] == rows["late"]["steady_approximation"] == "28"
                      and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"])
        elif suite == "cloudflare-observability-byte-pricing":
            row, old = rows["catalog"], reference["catalog"]
            passed = (old["profile"] is None and row["others"] == old["others"]
                      and row["revision"] != old["revision"] and row["profile"]["retrieved"] == "2026-12-02"
                      and row["profile"]["sources"] == contract["sources"]
                      and all(rows[name]["catalog"] == expected
                              and rows[name]["events"] == reference[name]["events"]
                              and reference[name]["catalog"] is None
                              for name, expected in contract["expected"].items()))
        elif suite == "bounded-historical-rsi-lookup":
            fields = ("status", "record_status", "message", "revision_valid", "calls", "reason")
            passed = (all(reference[name]["lookup"] is None and rows[name]["manual"] == reference[name]["manual"]
                          and [rows[name]["lookup"][key] for key in fields] == expected
                          for name, expected in contract["expected"].items())
                      and all(rows[name]["lookup"]["calls"] < reference[name]["manual"]["calls"]
                              for name in contract["fewer_git_processes"]))
        elif suite == "decision-aware-billing-block-evidence":
            def summarize_block(row):
                if row is None or "error" in row:
                    return row
                query = row["query"]
                return [*(row[key] for key in ("low", "high", "worst_case_gain_ceiling")),
                        None if query is None else [query[key] for key in
                        ("base_variant", "minimum_headroom", "if_enough", "if_short")]]

            row, old = rows["generated"], reference["generated"]
            passed = (all(reference[name] is None and summarize_block(rows[name]) == expected
                          for name, expected in contract["expected"].items())
                      and row["cases"] == row["correct"] == contract["trials"]
                      and row["positions"] == old["positions"] and row["targets"] == old["targets"]
                      and row["raw_required"] == old["raw_required"] == row["requested"] == row["exact_queries"]
                      and contract["minimum_questions"] <= row["exact_queries"] <= row["cases"]
                      and old["requested"] == 0)
        elif suite == "reviewed-shared-meter-ranges":
            def limits(value):
                if value is None:
                    return None
                low, high, direction = value
                return number(low, signed=True), number(high, signed=True), direction

            row, old = rows["generated"], reference["generated"]
            passed = (all((rows[name] == expected and "error" not in reference[name])
                          if "error" in expected else
                          (limits(rows[name]["bounds"]) == limits(expected["bounds"])
                           and rows[name]["echoed"] is True and reference[name]["echoed"] is False
                           and all(rows[name][key] == reference[name][key] for key in ("totals", "delta")))
                          for name, expected in contract["expected"].items())
                      and row["cases"] == row["matched"] == row["controlled"] == old["controlled"]
                      == contract["trials"] and row["targets"] == old["targets"] and old["narrowed"] == 0
                      and contract["minimum_narrowed"] <= row["narrowed"] <= row["cases"]
                      and contract["minimum_new_decisions"] <= row["new_decision"] <= row["narrowed"])
        elif suite in {"conditional-shared-usage-delta", "unknown-shared-meter-position"}:
            def limits(value):
                if value is None:
                    return None
                low, high, direction = value
                return number(low, signed=True), number(high, signed=True), direction

            row, old = rows["generated"], reference["generated"]
            seeded = (row["cases"] == row["matched"] == contract["trials"] and old["matched"] == 0
                      and contract["minimum_determinate"] <= row["determinate"] <= row["cases"])
            if suite == "conditional-shared-usage-delta":
                passed = (seeded and row["baseline_unknown"] == old["baseline_unknown"] == row["cases"]
                          and row["digest"] == old["digest"]
                          and all(limits(rows[name]["conditional"]) == limits(expected)
                                  and reference[name]["conditional"] is None
                                  and rows[name]["ordinary"] == reference[name]["ordinary"]
                                  and rows[name]["preserved"] is True
                                  for name, expected in contract["expected"].items()))
            else:
                passed = (seeded and row["unknown"] == old["unknown"] == row["cases"]
                          and row["targets"] == old["targets"]
                          and all(limits(rows[name]["bounds"]) == limits(expected)
                                  and reference[name]["bounds"] ==
                                  (None if name in contract["new_bounds"] else rows[name]["bounds"])
                                  and all(rows[name][key] == reference[name][key] for key in ("totals", "delta"))
                                  for name, expected in contract["expected"].items()))
        elif suite == "r2-class-switch-shared-usage":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(rows[name]["combined"] == target and reference[name]["combined"] is None
                          and rows[name]["storage_only"] == reference[name]["storage_only"]
                          for name, target in contract["expected"].items())
                      and row["cases"] == row["exact"] == contract["trials"] and row["targets"] == old["targets"]
                      and row["naive_misses"] == old["naive_misses"] >= contract["minimum_reversals"])
        elif suite == "r2-infrequent-object-residency":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(old_row["result"] is None and all(rows[name][key] == old_row[key]
                          for key in ("calendar", "footprint_charge"))
                          for name, old_row in reference.items() if name != "seeded")
                      and all(rows[name]["result"] == value for name, value in contract["expected"].items())
                      and all(rows[name]["commitment_charge"] == value for name, value in contract["charges"].items())
                      and rows["steady"]["calendar"] == rows["rotation"]["calendar"]
                      and rows["steady"]["footprint_charge"] == rows["rotation"]["footprint_charge"] == "1"
                      and row["cases"] == row["matched"] == contract["trials"] and row["target"] == old["target"])
        elif suite == "r2-storage-daily-peak-accounting":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(rows[name]["result"] == expected and reference[name]["result"] is None
                          and rows[name]["resident_cost"] == reference[name]["resident_cost"]
                          for name, expected in contract["expected"].items())
                      and all(rows[name]["result"] == {"error": error} for name, error in contract["errors"].items())
                      and rows["burst"]["resident_cost"] == rows["straddle"]["resident_cost"] == "0"
                      and row["cases"] == row["matched"] == contract["trials"] and row["digest"] == old["digest"])
        elif suite == "monotonic-model-transport-deadline":
            passed = (all(before["guarded"] is None and rows[name]["baseline"] == before["baseline"]
                          for name, before in reference.items())
                      and all(rows[name]["guarded"] == target for name, target in contract["changed"].items())
                      and all(rows[name]["guarded"] == rows[name]["baseline"] for name in contract["unchanged"])
                      and rows["swallowed-cancel"]["baseline"]["physical"]["primary"] == 2
                      and all(rows[name]["baseline"] == "authorized"
                              for name in ("past-before-callback", "shortened-before-callback")))
        elif suite == "async-model-operation-deadline":
            passed = (all(row["count_only"] == reference[name]["count_only"]
                          and reference[name]["with_deadline"] is None
                          and row["with_deadline"] == contract["expected"][name] for name, row in rows.items())
                      and rows["retry-sleep"]["with_deadline"]["physical"]["primary"] <
                      rows["retry-sleep"]["count_only"]["physical"]["primary"])
        elif suite == "close-inherited-model-attempt-scope":
            passed = rows == contract["expected"] and reference == contract["baseline"]
        elif suite == "async-model-transport-attempt-boundary":
            passed = (reference["scope"] is None and rows["scope"] == "protected"
                      and all(old["guarded"] is None and rows[name]["ordinary"] == old["ordinary"]
                              and rows[name]["guarded"] == contract["expected"][name]
                              for name, old in reference.items() if name != "scope"))
        elif suite == "model-retry-outer-provider-signals":
            passed = (all(rows[name][label] == old[label] for name, old in reference.items()
                          for label in ("stacked", "single"))
                      and all(old["guarded"] is None and rows[name]["guarded"] == contract["guarded"][name]
                              for name, old in reference.items())
                      and rows["recovery"]["single"][1] > 5000 >= rows["recovery"]["guarded"][1]
                      and rows["provider-stop"]["guarded"][0] < rows["provider-stop"]["stacked"][0]
                      and rows["long-delay"]["guarded"][0] < rows["long-delay"]["stacked"][0])
        elif suite == "python-nested-model-retry-signal":
            summary = rows["summary"]
            passed = (summary == reference["summary"] and summary["private"] is True and summary["truncated"] is False
                      and all(old["added"] == [] and old["legacy"] == rows[name]["legacy"]
                              and rows[name]["added"] == ([old["line"]] if name in contract["positive"] else [])
                              for name, old in reference.items() if name != "summary"))
        elif suite == "nested-model-retry-clamp":
            if rows["sdk-versions"] != reference["sdk-versions"] or rows["sdk-versions"] != contract["versions"]:
                raise ValueError("unexpected SDK evidence")
            for name, expected in contract["replays"].items():
                row, old = rows[name], reference[name]
                if [row["nested"], row["reduced"]] != expected or row["nested"] != old["nested"] or old["reduced"] is not None:
                    raise ValueError("unexpected retry control evidence")
            passed = (all(row["nested"][2:4] == row["reduced"][2:4] for name, row in rows.items() if name != "sdk-versions")
                      and rows["sustained"]["reduced"][0] < rows["sustained"]["nested"][0])
        elif suite == "rounded-forecast-billing-precision":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(rows[name]["outcome"] == expected for name, expected in contract["expected"].items())
                      and rows["unrounded"] == reference["unrounded"]
                      and row["cases"] == row["matched"] == contract["trials"] and row["targets"] == old["targets"]
                      and row["matched"] - old["matched"] >= contract["minimum_fixes"])
        elif suite == "decision-led-joint-credit-refinement":
            def refined_credit_decision(name, expected):
                row, old = rows[name], reference[name]
                result = row["result"]
                if (old["result"] is not None or result is None
                        or any(row[key] != old[key] for key in ("actual", "limit", "extra", "baseline", "before"))):
                    return False
                low, high, limit = result["witness"], result["upper"], row["limit"]
                decision = "within" if high <= limit else "exceeds" if low > limit else "unknown"
                return (low <= row["actual"] <= high and 0 <= result["work"] <= row["extra"]
                        and [low, high, decision, result["work"] == 0] == expected)
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(refined_credit_decision(name, expected) for name, expected in contract["expected"].items())
                      and row["cases"] == row["feasible"] == contract["trials"] and row["checksum"] == old["checksum"]
                      and row["baseline_unknown"] == old["baseline_unknown"]
                      and row["skip_work"] == row["cases"] - row["baseline_unknown"]
                      and row["resolved"] >= contract["minimum_resolved"] and row["still_unknown"] >= 1)
        elif suite == "bounded-joint-credit-frontier":
            def bounded_maximum(name, upper, exact):
                row, old = rows[name], reference[name]
                result = row["result"]
                return (old["result"] is None and all(row[key] == old[key] for key in
                                                     ("target", "old", "combinations", "cap"))
                        and result is not None and [result["upper"], result["exact"]] == [upper, exact]
                        and 0 <= result["pairs"] <= row["cap"]
                        and result["witness"] <= row["target"] <= result["upper"]
                        and (not exact or result["witness"] == upper)
                        and (name not in contract["without_search"] or result["pairs"] == 0))
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(bounded_maximum(name, *expected) for name, expected in contract["expected"].items())
                      and row["cases"] == row["matched"] == contract["trials"]
                      and row["targets"] == old["targets"] and row["loose"] == old["loose"] >= contract["minimum_loose"]
                      and row["zero_search"] >= contract["minimum_without_search"]
                      and row["combinations"] == old["combinations"] > row["processed_pairs"] > 0)
        elif suite == "joint-increment-shared-credit":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(reference[key]["bounds"] is None and rows[key]["actual"] == actual
                          and rows[key]["bounds"] == bounds and all(rows[key][field] == reference[key][field]
                                                                  for field in ("actual", "naive"))
                          for key, (actual, bounds) in contract["expected"].items())
                      and rows["shared"]["naive"] == [0, 0]
                      and row["cases"] == row["exact_min"] == row["safe"] == contract["trials"]
                      and row["oracle"] == old["oracle"]
                      and row["naive_misses"] == old["naive_misses"] >= contract["naive_misses"]
                      and contract["minimum_exact_upper"] <= row["exact_max"] < row["cases"])
        elif suite == "checked-frozen-worktrees":
            def checkout_scope_matches(name, old_dirty, new_dirty):
                before, after = reference[name], rows[name]
                return (before["dirty"] is old_dirty and after["dirty"] is new_dirty
                        and before["error"] is None and after["error"] is None
                        and before["rows"] == after["rows"] and before["worktree"] is None
                        and after["worktree"] == "tracked-and-untracked"
                        and before["transports"] == after["transports"] == 0)
            absent, old_absent = rows["missing-object"], reference["missing-object"]
            passed = (all(checkout_scope_matches(name, *flags) for name, flags in contract["worktrees"].items())
                      and rows["pin-changed"] == reference["pin-changed"] and rows["pin-changed"]["error"] is not None
                      and old_absent["error"] is None and old_absent["transports"] >= 1 and old_absent["new_packs"] >= 1
                      and absent["error"] is not None and absent["transports"] == absent["new_packs"] == 0
                      and old_absent["rows"] == {"one": 2} and reference["receipts"] is None
                      and rows["receipts"] == contract["receipts"])
        elif suite == "short-recording-critical-section":
            passed = rows == contract["improved"] and reference == contract["old"]
        elif suite == "position-aware-marginal-credit-bounds":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all([rows[name]["net"], rows[name]["error"]] == expected
                          and (rows[name]["error"] is not None or rows[name]["gross"] == reference[name]["gross"])
                          for name, expected in contract["expected"].items())
                      and row["cases"] == row["gross_matches"] == row["net_matches"] == contract["trials"]
                      and row["targets"] == old["targets"] and row["gross_matches"] == old["gross_matches"]
                      and old["net_matches"] < row["net_matches"] and row["tightens"] >= contract["minimum_tighter"])
        elif suite == "rounded-marginal-meter-bounds":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all([rows[name]["gross"], rows[name]["reason"]] == expected
                          for name, expected in contract["expected"].items())
                      and all(rows[name] == reference[name] for name in contract["unchanged"])
                      and row["cases"] == row["matched"] == old["unavailable"] == contract["trials"]
                      and row["targets"] == old["targets"] and row["unavailable"] == 0)
        elif suite == "continuous-marginal-meter-bounds":
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(reference[name]["candidate"] is None and rows[name]["endpoint"] == reference[name]["endpoint"]
                          and [rows[name]["candidate"], rows[name]["reason"]] == expected
                          for name, expected in contract["expected"].items())
                      and row["cases"] == row["matched"] == contract["trials"] and row["extremes"] == old["extremes"]
                      and row["endpoint_misses"] == old["endpoint_misses"] >= contract["minimum_endpoint_misses"])
        elif suite == "bounded-cache-probe-exploration":
            def probe_budget_outcome(name, target):
                row, old = rows[name], reference[name]
                after = row["budgeted"]
                return (old["budgeted"] is None and after is not None and after["quality"] is True
                        and all(row[key] == old[key] for key in ("workload", "baseline", "always"))
                        and [after["operation_counts"], after["cost_delta"], after["worst_window_delta"]] == target)
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(probe_budget_outcome(name, target) for name, target in contract["outcomes"].items())
                      and row["control"] == old["control"] and row["cases"] == row["qualified"] == contract["trials"]
                      and row["beat_always"] >= contract["beat_always"] and row["saved"] >= contract["min_saved"])
        elif suite == "bounded-cache-version-refresh":
            def version_refresh_outcome(name, expected):
                row, old = rows[name], reference[name]
                before, after = row["baseline"], row["candidate"]
                if (old["candidate"] is not None or row["workload"] != old["workload"]
                        or before != old["baseline"] or after is None):
                    return False
                fields = ("full", "probes", "stale", "worst_stale_seconds", "modeled_cost")
                return ([before["full"], *(after[key] for key in fields), before["output"] == after["output"]]
                        == expected and all(after[key] == before[key] for key in
                                            ("publishes", "notices", "invalidations", "requests", "denied", "missing")))
            row, old = rows["seeded"], reference["seeded"]
            passed = (all(version_refresh_outcome(name, expected)
                          for name, expected in contract["scenarios_outcome"].items())
                      and old["matched"] is None and row["cases"] == row["matched"] == contract["trials"]
                      and row["baseline"] == old["baseline"] and row["improved"] >= contract["minimum_improvements"])
        elif suite == "replay-fingerprint-export-continuity":
            def exported_fingerprint_ok(name, row):
                condition = name.split("/", 1)[1]
                old = reference[name]
                if row["private"] is not True:
                    return False
                if condition == "invalid":
                    return row == dict(code=2, private=True, rejected=True) and old["code"] == 0
                if condition in ("absent", "summary"):
                    return row == old
                return (row["code"] == 0 and row["legacy"] == old["legacy"]
                        and [row["field"], row["match"], row["check"], row["status"]] == contract["expected"][condition]
                        and old["status"] == "unknown-workload-digest")
            passed = all(exported_fingerprint_ok(name, row) for name, row in rows.items())
        elif suite == "measured-workload-fingerprint-gate":
            passed = (all(rows[name] == {"error": error} for name, error in contract["errors"].items())
                      and all([rows[name]["statuses"], rows[name]["pass_"], rows[name]["match"],
                               rows[name]["digest_kept"]] == expected
                              and rows[name]["report_private"] is True
                              for name, expected in contract["expected"].items())
                      and all(rows[name] == reference[name] for name in ("ordinary", "disabled"))
                      and all(reference[name]["pass_"] is True and reference[name]["match"] is None
                              for name in contract["false_savings_controls"]))
        elif suite == "measured-workload-partition-gate":
            passed = all(row["error"] == contract["errors"][key] if key in contract["errors"] else
                         row["cap"] == reference[key]["cap"] and row["observed"] == contract["expected"][key]
                         and (key != "ordinary" or row["digest"] == reference[key]["digest"])
                         for key, row in rows.items())
        elif suite == "byte-capacity-cache-replay":
            passed = all(row["error"] == contract["errors"][key] if key in contract["errors"] else
                         row["correct"] is True and (key != "ordinary" or row["digest"] == reference[key]["digest"])
                         and (key not in contract["origin_targets"] or row["origins"] == contract["origin_targets"][key])
                         for key, row in rows.items())
        elif suite == "weighted-cache-object-admission":
            passed = all(row["raw"] == reference[key]["raw"] and row["fixtures"] == (60 if key == "seeded" else 1)
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and row["target"] == contract["targets"].get(key))
                         for key, row in rows.items())
        elif suite == "reconcile-ai-token-meters":
            passed = (all(row["adapter"] is True and
                          (row["error"] == contract["errors"][key] if key in contract["errors"] else
                           row["observed"] == contract["expected"][key]) for key, row in rows.items())
                      and any(not row["adapter"] for row in reference.values()))
        elif suite == "prompt-shortening-under-cache-threshold":
            names = contract["comparable"]
            passed = (rows == reference and all(row["correct"] is True for row in rows.values())
                      and all(rows[key]["direction"] in {"same", "lower"} for key in names)
                      and any(rows[key]["direction"] == "lower" for key in names)
                      and all(rows[key]["direction"] == "unknown" for key in ("missing-usage", "stale")))
        elif suite == "cache-idle-expiry-replay":
            passed = all(row["raw"] == reference[key]["raw"] and row["fixtures"] == (80 if key == "seeded" else 1)
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and row["target"] == contract["targets"].get(key))
                         for key, row in rows.items())
        elif suite == "cache-absolute-age-cap":
            passed = all(row["raw"] == reference[key]["raw"] and row["fixtures"] == (80 if key == "seeded" else 1)
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and row["target"] == contract["targets"].get(key))
                         for key, row in rows.items())
        elif suite == "reuse-full-footprint-cache-capacities":
            passed = (all(row["independent"] is True and row["digest"] == reference[key]["digest"]
                          and row["replays"] == contract["replays"][key] for key, row in rows.items())
                      and number(rows["limit-sized"]["replays"]) < number(reference["limit-sized"]["replays"]))
        elif suite == "timed-cache-residency-accounting":
            passed = all(row["raw"] == reference[key]["raw"] and row["fixtures"] == (60 if key == "seeded" else 1)
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and row["target"] == contract["targets"].get(key))
                         for key, row in rows.items())
        elif suite == "partitioned-cache-scope-replay":
            passed = all(row["raw"] == reference[key]["raw"] and row["fixtures"] == (60 if key == "seeded" else 1)
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and row["target"] == contract["targets"].get(key))
                         for key, row in rows.items())
        elif suite == "transferable-cache-scope-allocation":
            passed = (rows == reference and all(row["correct"] is True and row["observed"] == contract["expected"][key]
                                               for key, row in rows.items())
                      and all(row["direction"] in {"lower", "same"}
                              for key, row in rows.items() if key != "unpriced-storage")
                      and any(row["direction"] == "lower" for row in rows.values())
                      and rows["unpriced-storage"]["direction"] == "unknown")
        elif suite == "scenario-regret-frontier":
            passed = all(row["raw"] == reference[key]["raw"] and row["fixtures"] == (50 if key == "seeded" else 1)
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and row["winners"] == contract["winners"].get(key))
                         for key, row in rows.items())
        elif suite == "scenario-regret-dependence":
            passed = all(row["raw"] == reference[key]["raw"] and row["fixtures"] == (50 if key == "seeded" else 1)
                         and (row["error"] == contract["errors"][key] if key in contract["errors"] else
                              row["correct"] is True and row["target"] == contract["targets"].get(key))
                         for key, row in rows.items())
        elif suite == "javascript-timer-callback-scope":
            fixed = 0
            passed = True
            for key, row in rows.items():
                control = reference[key]
                repeated = number(row["calls"][1]) > number(row["calls"][0])
                passed &= (all(row[field] == control[field] for field in ("calls", "other", "reference"))
                           and row["lines"] == contract["expected_lines"][key] and row["truncated"] is (key == "limit")
                           and repeated is (bool(row["lines"]) or key in contract["limitations"]))
                fixed += int(not repeated and len(row["lines"]) < len(control["lines"]))
            passed &= fixed >= contract["minimum_fixed_followups"]
        elif suite == "javascript-negative-source-fast-path":
            passed = all(set(row) == {"full", "brief"} and all(
                report["digest"] == reference[key][scope]["digest"]
                and report["truncated"] == reference[key][scope]["truncated"]
                and 100 * number(report["regex_passes"]) <= number(reference[key][scope]["regex_passes"]) * (
                    contract["max_ratio_percent"] if key in contract["reduced"] else 100)
                for scope, report in row.items()) for key, row in rows.items())
        elif suite == "javascript-marker-free-files":
            passed = (all(set(row) == {"full", "brief"} and all(
                side["digest"] == reference[key][mode]["digest"] and side["mask_calls"] == contract["mask_calls"][key]
                and number(side["mask_bytes"]) <= number(reference[key][mode]["mask_bytes"]) for mode, side in row.items())
                for key, row in rows.items()) and number(rows["mixed"]["full"]["mask_bytes"]) <
                number(reference["mixed"]["full"]["mask_bytes"]))
        elif suite == "repeat-external-budget-checkpoint":
            passed = (all(row["quality"] == reference[key]["quality"] and row["transactions"] ==
                          reference[key]["transactions"] and row["writes"] == contract["writes"][key]
                          and reference[key]["writes"] == contract["baseline_writes"][key] for key, row in rows.items())
                      and rows["concurrent"]["quality"]["decisions"] == {"admitted": 18, "deferred": 12, "observation": 30}
                      and rows["freeze"]["quality"]["decisions"] == ["admitted", "duplicate", "frozen"]
                      and rows["mixed"]["quality"]["rejected"] == 1)
        elif suite == "external-checkpoint-read-hint":
            passed = True
            for key, row in rows.items():
                old, trial = row["control"], row["prototype"]
                passed &= (row["stable"] is True and all(
                    old[field] == reference[key]["control"][field] for field in
                    ("outcome", "writes", "locks", "probes", "shortcuts"))
                    and trial["outcome"] == old["outcome"] and trial["writes"] == old["writes"]
                    and trial["probes"] == contract["probes"][key] and trial["shortcuts"] == contract["shortcuts"][key]
                    and number(old["locks"]) - number(trial["locks"]) == number(trial["shortcuts"]))
                if key in contract["timed"]:
                    passed &= (0 < 100 * number(trial["median_us"]) <=
                               contract["median_ratio_percent"] * number(old["median_us"]))
            passed &= (rows["stale"]["prototype"]["outcome"]["rejected"] == 1
                       and rows["concurrent"]["prototype"]["outcome"]["decisions"] ==
                       {"admitted": 18, "deferred": 12, "observation": 30})
        elif suite == "unreported-allowance-headroom":
            passed = all(row["raw"] == reference[key]["raw"] and (
                row["error"] == contract["errors"][key] and row["quotes"][1] == 0 if key in contract["errors"] else
                row["correct"] is True and row["observed"] == contract["targets"].get(key)
                and row["quotes"][0] == row["quotes"][1] == reference[key]["quotes"][0]) for key, row in rows.items())
        elif suite == "priced-reporting-gap-headroom":
            passed = all(row["raw"] == reference[key]["raw"] and row["quotes"][0] == reference[key]["quotes"][0] and (
                row["error"] == contract["errors"][key] and row["quotes"][1] == 0 if key in contract["errors"] else
                row["correct"] is True and row["observed"] == contract["targets"].get(key)
                and number(row["quotes"][1]) - number(row["quotes"][0]) == contract["extra_quotes"][key])
                for key, row in rows.items())
        elif suite == "reporting-gap-high-band-transfer":
            controls = contract["controls"]
            passed = (rows == reference and all(row["correct"] is True and row["observed"] == controls.get(key)
                      and row["count"] == (1 if key in controls else contract["holdouts_per_regime"])
                      for key, row in rows.items())
                      and all(row["results"]["high"].get("missed-crossing", 0) == 0 for row in rows.values())
                      and any(number(row["results"]["high"].get("caught-crossing", 0)) >
                              number(row["results"]["reported"].get("caught-crossing", 0)) for row in rows.values())
                      and rows["unknown-price"]["results"]["high"] == {"unknown": 1})
        elif suite == "conditional-reporting-gap-headroom":
            passed = all(row["correct"] is True and row["raw"] == reference[key]["raw"]
                         and row["observed"] == contract["targets"].get(key)
                         and row["extra"] == contract["extra_quotes"][key] for key, row in rows.items())
        elif suite == "reuse-identical-forecast-quotes":
            passed = all(row["digest"] == reference[key]["digest"] and row["independent"] is True
                         and row["error"] == reference[key]["error"] and
                         number(reference[key]["calls"]) - number(row["calls"]) == contract["saved"][key]
                         for key, row in rows.items())
        elif suite == "supabase-implicit-column-projection":
            passed = (all(row["lines"] == contract["lines"][key] and row["private"] is True and all(
                row[field] == reference[key][field] for field in ("other", "ordinary", "payload"))
                for key, row in rows.items())
                and number(rows["direct"]["payload"][0]) > 100 * number(rows["direct"]["payload"][1])
                and sum(bool(row["lines"]) and not reference[key]["lines"] for key, row in rows.items()) >= 7)
        elif suite == "supabase-head-projection-parity":
            head, get, mutation = rows["head-only"]["payload"]
            passed = (all(row["lines"] == contract["lines"][key] and all(row[field] == reference[key][field]
                for field in ("other", "ordinary", "payload")) for key, row in rows.items())
                and head == ["HEAD", 0] and get[0] == "GET" and mutation == ["PATCH", get[1]] and number(get[1]) > 2048
                and sum(len(reference[key]["lines"]) > len(row["lines"]) for key, row in rows.items()) == 4)
        elif suite == "supabase-embedded-wildcard-projection":
            small, large = rows["basic"]["payload"]
            difference = number(small[0]) - number(small[1])
            passed = (all(row["lines"] == ([3] if key in contract["positive"] else []) and all(
                row[field] == reference[key][field] for field in ("other", "ordinary", "payload"))
                for key, row in rows.items()) and small[2] is True and large[2] is True
                and number(large[0]) - number(large[1]) == 8 * difference and difference > 2048
                and not any(row["lines"] for row in reference.values()))
        elif suite == "supabase-exact-count-cost-signal":
            database = rows["database"]
            before, indexed, drift = (database[key] for key in ("initial", "indexed", "drift"))
            passed = (all(row["lines"] == ([3] if key in contract["positive"] else []) and
                row["other"] == reference[key]["other"] and row["ordinary"] == reference[key]["ordinary"]
                and not reference[key]["lines"] for key, row in rows.items() if key != "database")
                and before["actual"] == 200 and before["visits"] == 20000 and indexed["visits"] == indexed["actual"] == 1
                and drift["actual"] == 10100 and drift["visits"] == 20000
                and number(drift["estimated"]) * 4 < number(drift["actual"])
                and all(item["planned_executed"] is False for item in (before, indexed, drift)))
        elif suite == "postgres-execution-plan-evidence":
            passed = (all(not row["available"] for row in reference.values()) and all(
                row["available"] is True and row["unchanged"] is True and row["private"] is True
                and row["actual_database_time"] is True and row["error"] == contract["errors"].get(key)
                and row["values"] == contract["targets"].get(key) for key, row in rows.items()))
        elif suite == "postgres-plan-policy-proxies":
            passed = all(not reference[key]["available"] and row["available"] is True and row["private"] is True
                         and row["legacy"] == reference[key]["legacy"] == ["20000", "200"]
                         and row["counts"] == reference[key]["counts"] == [200, 200]
                         and row["export_status"] == (2 if key in contract["invalid"] else 0)
                         and row["gate"] == contract["targets"].get(key)
                         and (key in contract["invalid"] or (row["coverage"] == "partial" and row["no_cost"] is True
                              and row["version"] == 1 and row["window"] == contract["window"]
                              and row["known_duration"] is True
                              and row["values"][:2] == [contract["scan_values"].get(key, "200"), "1"]))
                         for key, row in rows.items())
        elif suite == "postgres-read-only-index-benefit":
            passed = True
            for key, row in rows.items():
                prior = reference[key]
                control, indexed = (row["samples"][side] for side in ("control", "indexed"))
                if (row["contents_equal"] is not True or prior["contents_equal"] is not True
                        or row["count_results"] != prior["count_results"]
                        or row["count_results"] != [contract["expected_counts"][key]] * 2
                        or row["inserted"] != prior["inserted"] or row["inserted"] != contract["inserted"][key]
                        or len(control) != len(indexed) or len(control) != contract["repetitions"]):
                    raise ValueError("index trial did not preserve the frozen workload and output")
                passed &= number(row["index_bytes"]) <= contract["additional_index_bytes_limit"]
                for original, trial in zip(control, indexed, strict=True):
                    for field in ("wal_records", "wal_bytes"):
                        passed &= number(trial[field]) <= number(original[field])
                    if key == "selective-read":
                        passed &= number(trial["visits"]) * contract["required_scan_reduction"] <= number(original["visits"])
        elif suite == "postgres-plan-write-evidence":
            names = ("wal_records", "wal_bytes", "wal_full_page_images")
            before, after = (rows[key]["raw"] for key in contract["database"])
            passed = all(number(new) > number(old) > 0 for old, new in zip(before[:2], after[:2], strict=True))
            for key, row in rows.items():
                prior = reference[key]
                passed &= (row["unchanged"] is True and row["private"] is True and prior["fields"] is None
                           and not prior["usage"] and row["error"] == contract["errors"].get(key))
                if key in contract["errors"]:
                    continue
                raw = row["raw"] if key in contract["database"] else contract["values"].get(key)
                fields = None if raw is None else dict(zip(names, raw, strict=True))
                usage = None if key == "planned" else {
                    name: dict(unit="bytes" if name == "wal_bytes" else "count", value=value)
                    for name, value in (fields or {}).items()}
                passed &= (row["legacy"] == prior["legacy"] and row["mode"] == prior["mode"]
                           and row["export_error"] == prior["export_error"] and row["gate"] == contract["gates"].get(key)
                           and row["fields"] == fields and row["usage"] == usage)
        elif suite == "route-balanced-lesson-retrieval":
            passed = True
            for key, trials in rows.items():
                old_trials = reference[key]
                expected_length = contract["seeded_trials"] if key == "seeded" else 1
                if len(trials) != expected_length or len(old_trials) != expected_length:
                    raise ValueError("unexpected route memory trial count")
                for row, old in zip(trials, old_trials, strict=True):
                    passed &= (row["available"] is True and old["available"] is False and row["private"] is True
                               and all(row[field] == old[field] for field in ("ordinary", "ordinary_error", "expected",
                                       "eligible", "covered", "individual_calls")))
                    if key in contract["errors"]:
                        passed &= row["error"] == contract["errors"][key]
                        continue
                    passed &= (row["error"] is None and row["matches"] is True and row["actual"] == row["expected"]
                               and number(row["calls"]) <= number(row["individual_calls"]))
                    if key in contract["max_byte_percent"]:
                        passed &= (100 * number(row["bytes"][1]) <= contract["max_byte_percent"][key] * number(row["bytes"][0]))
                    if key in contract["expected_ids"]:
                        passed &= row["actual"] == contract["expected_ids"][key]
        elif suite == "trace-specific-lesson-eligibility":
            passed = all(row["available"] is True and not reference[key]["available"] and row["private"] is True
                         and row["error"] == contract["errors"].get(key)
                         and (key in contract["errors"] or (row["targets"] == contract["targets"][key]
                              and row["tags"] == reference[key]["tags"]
                              and row["assignments"] == contract["assignments"].get(key)
                              and (key not in contract["unchanged"] or row["digest"] == reference[key]["digest"])))
                         for key, row in rows.items())
        elif suite == "overlapping-meter-window-bounds":
            seeded = rows["seeded"]
            passed = all(row["ordinary"] == reference[key]["ordinary"] and row["sum_status"] == reference[key]["sum_status"]
                         and reference[key]["value"] is None and row["unchanged"] is True and row["value"] == expected
                         and row["coverage"] == ("complete" if expected[0] == "matched" else "partial")
                         and row["exact_value"] == (expected[1] if expected[0] == "matched" else None)
                         for key, expected in contract["targets"].items() for row in [rows[key]])
            passed &= (rows["scope"]["sources"] == contract["scope_sources"]
                       and rows["scope"]["excluded"] == contract["scope_excluded"]
                       and seeded["feasible"] == reference["seeded"]["feasible"]
                       and seeded["trials"] == seeded["passed"] == contract["seeded_trials"]
                       and reference["seeded"]["trials"] == reference["seeded"]["passed"] == 0
                       and rows["max-meters"] == {"available": True, "count": 100, "correct": True}
                       and reference["max-meters"]["available"] is False)
        elif suite == "disjoint-window-solver-bypass":
            passed = all(row["digest"] == reference[key]["digest"] and row["meters"] == reference[key]["meters"]
                         and row["status"] == reference[key]["status"] and row["sample_count"] == contract["repetitions"]
                         and (row["graph_calls"] == 0 and reference[key]["graph_calls"] == 2 * row["meters"]
                              if key in contract["disjoint"] else row["graph_calls"] == reference[key]["graph_calls"])
                         and number(row["median_ns"]) > 0 for key, row in rows.items())
        elif suite == "surrounding-window-meter-evidence":
            seeded = rows["seeded"]
            passed = (seeded["trials"] == seeded["correct"] == seeded["supported"] == contract["seeded_trials"]
                      and reference["seeded"]["supported"] == 0
                      and rows["outside-another-scope"]["excluded"] == contract["excluded"])
            for key, row in rows.items():
                if key == "seeded":
                    continue
                passed &= (row["ordinary"] == reference[key]["ordinary"] and row["unchanged"] is True
                           and row["error"] == contract["errors"].get(key))
                if key in contract["errors"]:
                    continue
                if key in contract["unchanged"]:
                    passed &= row["digest"] == reference[key]["digest"] == row["ordinary"]
                else:
                    expected = contract["targets"][key]
                    passed &= (row["bounds"] == expected and row["status"] == expected[0]
                               and row["context"] == contract["context"] and reference[key]["context"] is None
                               and row["exact"] == (expected[1] if expected[0] == "matched" else None)
                               and row["coverage"] == ("complete" if expected[0] == "matched" else "partial"))
        elif suite == "bounded-physical-usage-gates":
            seeded = rows["seeded"]
            passed = (reference["seeded"]["used"] == 0
                      and seeded["trials"] == seeded["correct"] == seeded["used"] == contract["seeded_trials"]
                      and all(row["unchanged"] is True and row["error"] == contract["errors"].get(key)
                              and (key in contract["errors"] or (row["verdict"] == contract["outcomes"][key]
                                   and row["exact_missing"] is True and (row["bounds"] is None) == (key in contract["unchanged"])
                                   and (key not in contract["unchanged"] or row["digest"] == reference[key]["digest"])))
                              for key, row in rows.items() if key != "seeded"))
        elif suite == "reconciled-usage-policy-export":
            passed = rows["cost"]["ordinary_coverage"] == reference["cost"]["ordinary_coverage"] == "complete" and all(
                row["available"] is True and not reference[key]["available"] and row["private"] is True
                and row["ordinary"] == reference[key]["ordinary"]
                and row["export_status"] == (2 if key in contract["invalid"] else 0)
                and (key in contract["invalid"] or (row["shape"] is True and row["gate"] == contract["gates"][key]
                     and row["values"] == ["count", *contract["values"][key]]))
                for key, row in rows.items())
        elif suite == "identifying-meter-export-window":
            seeded = rows["seeded"]
            passed = (reference["seeded"]["hits"] == 0 and seeded["hits"] == contract["seeded_trials"]
                      and seeded["informative"] >= contract["minimum_informative"] and seeded["proofs"] >= seeded["informative"]
                      and seeded["failures"] == 0 and seeded["assignments"] > seeded["proofs"]
                      and all(row["unchanged"] is True and row["before"] == reference[key]["before"]
                              and row["error"] == contract["errors"].get(key)
                              and (key in contract["errors"] or (row["stripped_equal"] is True
                                   and row["windows_unchanged"] is True and row["values"] == contract["targets"].get(key)
                                   and row["status"] == reference[key]["status"]))
                              for key, row in rows.items() if key != "seeded"))
        elif suite == "least-effort-meter-measurement-plan":
            seeded = rows["seeded"]
            passed = (reference["seeded"]["supported"] == 0
                      and seeded["supported"] == seeded["checked"] == contract["seeded_trials"]
                      and seeded["faults"] == 0 and seeded["plans"] >= contract["minimum_plans"]
                      and all(row["control"] == reference[key]["control"] and row["unchanged"] is True
                              and row["error"] == contract["errors"].get(key)
                              and (key in contract["errors"] or (row["equal"] is True
                                   and row["available"] is (key != "not-requested")
                                   and row["values"] == contract["targets"].get(key)))
                              for key, row in rows.items() if key != "seeded"))
        elif suite == "decision-first-usage-collection":
            seeded = rows["seeded"]
            passed = (rows == reference and seeded["cases"] == seeded["matches"] == seeded["intact"] == contract["trials"]
                      and seeded["avoided"] >= contract["minimum_avoided"]
                      and seeded["decision_reads"] < seeded["exact_reads"]
                      and number(seeded["decision_effort"]) < number(seeded["exact_effort"]) < number(seeded["whole_effort"])
                      and all(row["reads"] == contract["reads"][key] and row["formula_valid"] is True
                              and (row["outcome"] == row["truth"] if key not in contract["unresolved"] else
                                   row["outcome"][0] is False and row["closed"] is (key in contract["blocked"]))
                              for key, row in rows.items() if key != "seeded"))
        elif suite == "batched-admission-history-lookup":
            passed = True
            for key, row in rows.items():
                prior = reference[key]
                name = key.split("-", 1)[1]
                rules = contract["cases"][name]
                passed &= (row["contents"] == prior["contents"] == [{"units": rules["total"]}, {"units": 0}, False, rules["stored"]]
                           and row["outcomes"] == prior["outcomes"] == rules["outcomes"]
                           and row["order"] == prior["order"] and row["error"] == prior["error"] == contract["errors"].get(name)
                           and row["receipt_shape"] is True and prior["stats"]["lookups"] == rules["before"]
                           and row["stats"]["lookups"] == rules["after"] and row["stats"]["max_parameters"] == rules["parameters"]
                           and all(row["stats"][metric] == prior["stats"][metric]
                                   for metric in ("transactions", "writes", "reads")))
        elif suite == "batched-settlement-receipt-lookup":
            passed = True
            for key, row in rows.items():
                prior = reference[key]
                name = key.split("-", 1)[1]
                rules = contract["cases"][name]
                expected = [{"units": rules["units"]}, {"units": 0}, rules["frozen"], *rules["counts"]]
                passed &= (row["contents"] == prior["contents"] == expected and row["state"] == prior["state"]
                           and row["error"] == prior["error"] == contract["errors"].get(name)
                           and prior["stats"]["receipt_reads"] == rules["before"]
                           and row["stats"]["receipt_reads"] == rules["after"] and row["stats"]["tokens"] == rules["tokens"]
                           and all(row["stats"][metric] == prior["stats"][metric] for metric in
                                   ("transactions", "reads", "receipt_writes", "cycle_writes")))
        elif suite == "grouped-settlement-receipt-writes":
            passed = True
            for key, row in rows.items():
                prior = reference[key]
                name = key.split("-", 1)[1]
                rules = contract["cases"][name]
                passed &= (row["contents"] == prior["contents"] and row["state"] == prior["state"]
                           and row["error"] == prior["error"] == contract["errors"].get(name)
                           and prior["stats"].get("receipt_writes", 0) == rules["before"]
                           and row["stats"].get("receipt_writes", 0) == rules["after"]
                           and all(row["stats"].get(metric, 0) == prior["stats"].get(metric, 0)
                                   for metric in ("receipt_reads", "reads", "cycle_writes", "transactions", "injected"))
                           and (name not in contract["targeted"] or row["contents"] == contract["targeted"][name]))
        elif suite == "grouped-admission-reservation-writes":
            passed = True
            for key, row in rows.items():
                prior = reference[key]
                name = key.split("-", 1)[1]
                rules = contract["cases"][name]
                passed &= (all(row[field] == prior[field] for field in
                               ("contents", "outcomes", "order", "error", "receipt_shape"))
                           and row["receipt_shape"] is True and row["error"] == contract["errors"].get(name)
                           and prior["stats"].get("writes", 0) == rules["before"] and row["stats"].get("writes", 0) == rules["after"]
                           and all(row["stats"].get(metric, 0) == prior["stats"].get(metric, 0)
                                   for metric in ("lookups", "reads", "transactions", "in_flight_reads", "injected")))
                if name in contract["targeted"]:
                    expected = contract["targeted"][name]
                    passed &= (row["contents"] == expected["contents"] and row["order"] == expected["order"]
                               and row["state"] == prior["state"] and row["retry"] == prior["retry"] == expected.get("retry"))
        elif suite == "batched-ledger-lifecycle-overhead":
            size = contract["jobs"]
            passed = True
            for key, row in rows.items():
                backend, mode, _, shape = key.split("-")
                control = rows[f"{backend}-{mode}-prior-single"]
                clocks = size if backend == "postgres" and mode == "fresh" else 0
                transactions = 2 * (size if shape == "single" else size // contract["batch"])
                expected = dict(statements=contract["statements"][key], transactions=transactions, database_clocks=clocks)
                passed &= (all(row[field] == reference[key][field] for field in
                               ("counts", "outcomes", "receipts", "contents", "settled", "digest"))
                           and all(row[field] == control[field] for field in ("outcomes", "receipts", "contents", "settled", "digest"))
                           and row["outcomes"] == {("admitted" if mode == "fresh" else "duplicate"): size}
                           and row["settled"] == row["receipts"] == size
                           and row["contents"] == [{"units": 4 * size}, {"units": 0}, False, size]
                           and row["counts"] == expected and len(row["observed_ns"]) == contract["repetitions"]
                           and number(row["median_ns"]) > 0)
        elif suite == "deadline-aware-ledger-batch-replay":
            seeded = rows["seeded"]
            passed = (seeded["successes"] == seeded["trials"] == contract["seeded_trials"]
                      and all(row["available"] is True and reference[key]["available"] is False for key, row in rows.items())
                      and all(row["unchanged"] is True and row["error"] == contract["errors"].get(key)
                              and (key in contract["errors"] or (row["checks"] is True and row["compact"] is True
                                   and row["kind"] == "simulation" and row["meaning"] == contract["targets"][key]
                                   and row["avoided"] == max(0, row["meaning"][0][0] - row["meaning"][1][0])))
                              for key, row in rows.items() if key != "seeded"))
        elif suite == "minimum-batch-wait-cap":
            seeded = rows["seeded"]
            passed = (reference["seeded"]["seen"] == 0
                      and seeded["seen"] == seeded["correct"] == seeded["trials"] == contract["trials"]
                      and all(row["ordinary"] == reference[key]["ordinary"] and row["unchanged"] is True
                              and row["error"] == contract["errors"].get(key)
                              and (key in contract["errors"] or (row["legacy"] is True
                                   and row["value"] == contract["targets"].get(key)))
                              and row["calls"] <= contract["calls"].get(key, 10)
                              for key, row in rows.items() if key != "seeded"))
        elif suite == "bounded-async-task-footprint":
            stress = rows["stress"]
            passed = 100 * number(stress["workers"]["median_bytes"]) <= contract["memory_percent"] * number(stress["gather"]["median_bytes"])
            for key, variants in rows.items():
                fixture = contract["fixtures"][key]
                baseline_tasks = variants["gather"]["counts"]
                bounded_tasks = variants["workers"]["counts"]
                passed &= (baseline_tasks["pending"] == fixture["jobs"]
                           and bounded_tasks["pending"] == min(fixture["jobs"], fixture["limit"])
                           and all(baseline_tasks[field] == bounded_tasks[field] == limit
                                   for field, limit in fixture["expected"].items())
                           and baseline_tasks["output"] == bounded_tasks["output"]
                           and all(row["counts"] == reference[key][label]["counts"]
                                   and number(row["median_ns"]) > 0 and number(row["median_bytes"]) > 0
                                   and row["time_samples"] == row["memory_samples"] == contract["repetitions"]
                                   for label, row in variants.items()))
        elif suite == "asyncio-eager-comprehension-signal":
            passed = all(row["lines"] == contract["lines"].get(key, []) and row["brief"] == row["lines"]
                         and row["path"] is True and row["sanitized"] is True and row["topic"] is (key in contract["lines"])
                         and row["other"] == reference[key]["other"] and not reference[key]["lines"] for key, row in rows.items())
        elif suite == "async-worker-failure-contract-transfer":
            if not (rows == reference and all(
                    all(arm["remaining"] == 0 for arm in row.values()) for row in rows.values())
                    and all(rows[key]["gather"] == rows[key]["workers"] for key in contract["controls"])
                    and all(rows[key]["gather"]["status"] == "FixtureFailure"
                            and len(rows[key]["gather"]["effects"]) == contract["jobs"] - 1
                            for key in contract["failure"])):
                raise ValueError("matched async behavior controls did not hold")
            passed = all(rows[key]["gather"] == rows[key]["workers"] for key in contract["failure"])
        elif suite == "direct-messages-cache-meter-import":
            passed = all(row["available"] is True and reference[key]["available"] is False
                         and row["manual"] == reference[key]["manual"] and row["private"] is True
                         and row["code"] == (2 if key in contract["invalid"] else 0)
                         and (key in contract["invalid"] or (row["match"] is True and row["scoped"] is True
                              and row["counters"] == contract["targets"][key][0]
                              and row["diagnostics"] == contract["targets"][key][1]))
                         for key, row in rows.items())
        elif suite == "direct-responses-cache-meter-import":
            passed = all(row["available"] is True and reference[key]["available"] is False
                         and row["manual"] == reference[key]["manual"] and row["private"] is True
                         and row["code"] == (2 if key in contract["invalid"] else 0)
                         and (key in contract["invalid"] or (row["equals"] is True
                              and [row["values"], row["diag"]] == contract["expected"][key]))
                         for key, row in rows.items())
        elif suite == "ambleout-classified-replay-coverage":
            passed = all(rows[name] == expected and reference[name] == contract["baseline"][name]
                         for name, expected in contract["synthetic"].items())
            for name in contract["archived"]:
                row, old = rows[name], reference[name]
                passed &= (row["legacy"] == old["legacy"] and row["origin"] == old["origin"]
                           and row["absolute"] is old["absolute"] is True and row["skipped"] == ["0", "0"]
                           and row["pipeline"] == {"baseline_skipped": "0", "candidate_skipped": "0"})
        elif suite == "r2-conditional-publish-attempt-cost":
            passed = True
            for name, pair in rows.items():
                direct, coalesced = pair["direct"], pair["coalesced"]
                passed &= (reference[name]["coalesced"] is None
                           and all(value == reference[name]["direct"][key]
                                   for key, value in direct.items() if key != "elapsed_ns")
                           and direct["matches"] is coalesced["matches"] is True
                           and all(direct[field] == coalesced[field] for field in contract["parity"])
                           and [[arm["counts"][key] for key in contract["metrics"]] for arm in (direct, coalesced)]
                           == contract["work"][name]
                           and [arm["usd"] for arm in (direct, coalesced)] == contract["usd"][name]
                           and all(number(arm["elapsed_ns"]) > 0 for arm in (direct, coalesced)))
        elif suite == "r2-list-index-demand-warmup":
            passed = True
            for name, row in rows.items():
                direct, eager, delayed = (row[key] for key in ("direct", "eager", "delayed"))
                passed &= (reference[name] == dict(direct=direct, eager=eager, delayed=None, metadata=None)
                           and delayed["exact"] is eager["exact"] is direct["exact"] is True
                           and all(delayed[field] == eager[field] == direct[field]
                                   for field in ("read_requests", "denied", "fingerprint"))
                           and delayed["counts"]["write"] == eager["counts"]["write"] == direct["counts"]["write"]
                           and [delayed["counts"][key] for key in ("list", "index_put", "index_get")] == contract["work"][name]
                           and row["metadata"] == contract["metadata"][name]
                           and [number(branch["projected"]["usd"]) for branch in (direct, eager, delayed)]
                           == list(map(number, contract["price"][name])))
        elif suite == "r2-versioned-list-index-economics":
            passed = True
            for name, pair in rows.items():
                direct, indexed = pair["direct"], pair["indexed"]
                passed &= (reference[name] == {"direct": direct, "indexed": None}
                           and direct["exact"] is indexed["exact"] is True
                           and all(direct[field] == indexed[field]
                                   for field in ("read_requests", "denied", "fingerprint"))
                           and direct["counts"]["write"] == indexed["counts"]["write"]
                           and [direct["counts"]["list"], indexed["counts"]["list"], indexed["counts"]["index_put"],
                                indexed["counts"]["index_get"], indexed["fallback"]] == contract["work"][name]
                           and [number(direct["projected"]["usd"]), number(indexed["projected"]["usd"])]
                           == list(map(number, contract["price"][name])))
        elif suite == "r2-action-analytics-import":
            passed = rows["workers"] == reference["workers"]
            for name, row in rows.items():
                if name == "workers":
                    continue
                passed &= (reference[name] == {"available": False} and row["available"] is True
                           and row["private"] is row["unchanged"] is True
                           and row["error"] == contract["errors"].get(name))
                if row["error"] is None:
                    passed &= (row["scoped"] is row["partial"] is True
                               and [row["totals"], row["truncated"], row["unclassified"], row["missing"],
                                    row["operations"]] == contract["expected"][name])
        elif suite == "wrangler-r2-declaration-discovery":
            passed = True
            for name, row in rows.items():
                old = reference[name]
                paths = contract["positive"].get(name, [])
                expected_signals = [dict(path=path, line=1, kind="r2-binding") for path in paths] if paths else None
                passed &= (old["evidence"] is None and old["meter_count"] == 0
                           and row["evidence"] == expected_signals
                           and row["brief"] is bool(paths) and row["private"] is True and row["claims"] == paths
                           and row["legacy"] == old["legacy"] and row["reads"] == old["reads"]
                           and row["meter_count"] == (contract["meter_count"] if paths else 0))
        elif suite == "cloudflare-r2-rounded-catalog":
            passed = rows["workers"] == reference["workers"] and rows["workers"]["total"] == "6.5"
            for name, row in rows.items():
                if name == "workers":
                    continue
                passed &= (reference[name] == {"present": False} and row["present"] is True
                           and row["error"] == contract["errors"].get(name))
                if row["error"] is None:
                    passed &= (row["source"] is True and row["fixed"] == "0" and row["retrieved"] == "2026-12-02"
                               and [row["total"], row["known"]] == contract["totals"][name]
                               and row["unknown"] == contract["unknown"].get(name, [])
                               and row["stale"] == (["assets"] if name == "stale-prices" else [])
                               and row["units"] == contract["units"].get(name, {})
                               and row["costs"] == contract["costs"][name])
        elif suite == "rounded-monthly-billable-quantities":
            seeded = rows["seeded"]
            passed = (reference["seeded"]["tested"] == 0
                      and seeded["tested"] == seeded["correct"] == seeded["trials"] == contract["trials"]
                      and all(row["error"] == contract["errors"].get(name) and row["legacy"] == reference[name]["legacy"]
                              and (name in contract["errors"]
                                   or (row["line"] == contract["targets"][name] and row["direct"] is True))
                              for name, row in rows.items() if name != "seeded"))
        elif suite == "postgres-self-time-meter-evidence":
            expected_calls = {"parent": 64, "leaf": 128}
            passed = rows["live"]["obtained"]["counts"] == reference["live"]["obtained"]["counts"] == expected_calls
            for name, row in rows.items():
                passed &= (row["private"] is row["unchanged"] is True
                           and row["error"] == contract["errors"].get(name)
                           and (name == "live" or row["legacy"] == reference[name]["legacy"]))
                if row["error"] is None:
                    data = row["obtained"] if name == "live" else contract["expected"][name]
                    usage = {f"function.{key}": dict(unit="count", value=None if value is None else str(value))
                             for key, value in data["counts"].items()}
                    usage.update({f"function_self.{key}": dict(unit="ms", value=value)
                                  for key, value in data.get("self_ms", {}).items()})
                    passed &= (row["self_ms"] == data.get("self_ms") and row["inclusive_ms"] == data.get("inclusive_ms")
                               and row["usage"] == usage and row["coverage"] == "partial"
                               and row["gates"] == [contract["self_gate"][name], [False, "unknown"]])
        elif suite == "postgres-inclusive-function-time-additivity":
            for name, row in rows.items():
                old = reference[name]
                if not (row["oracle"] is old["oracle"] is True and row["result"] == old["result"]
                        and {key: value["calls"] for key, value in row["functions"].items()} == contract["calls"][name]
                        and {key: value["calls"] for key, value in old["functions"].items()} == contract["calls"][name]):
                    raise ValueError("function profiling workload changed")
                functions = row["functions"].values()
                if functions:
                    total = sum(number(value["inclusive_ms"]) for value in functions)
                    own = sum(number(value["self_ms"]) for value in functions)
                    if (not all(number(value["inclusive_ms"]) >= number(value["self_ms"]) for value in functions)
                            or total != number(row["inclusive_sum_ms"]) or own != number(row["self_sum_ms"])):
                        raise ValueError("invalid function timing counters")
                elif row["inclusive_sum_ms"] is not None or row["self_sum_ms"] is not None:
                    raise ValueError("untracked timing must remain unknown")
            top = rows["top-level"]
            if abs(number(top["inclusive_sum_ms"]) - number(top["self_sum_ms"])) > number(".01"):
                raise ValueError("independent top-level function timings differ")
            passed = all(100 * number(rows[name]["inclusive_sum_ms"])
                         <= number(contract["maximum_ratio_percent"]) * number(rows[name]["self_sum_ms"])
                         for name in contract["complete"])
        elif suite == "postgres-transaction-helper-evidence":
            passed = (number(rows["live-reverse"]["obtained"]) >= number(contract["minimum_direct"])
                      and rows["live-improved"]["obtained"] == rows["changed-output"]["obtained"] == "1")
            for name, row in rows.items():
                old = reference[name]
                passed &= (row["unchanged"] is row["private"] is True and old["counts"] is None
                           and row["error"] == contract["errors"].get(name))
                if row["error"] is None:
                    counts = ({"policy-identity": row["obtained"]} if name in contract["live"]
                              else contract["counts"].get(name))
                    usage = {} if counts is None else {field: dict(unit="count", value=value)
                                                       for field, value in counts.items()}
                    passed &= (row["legacy"] == old["legacy"] and row["counts"] == counts and row["usage"] == usage
                               and row["gate"] == contract["gates"].get(name))
        elif suite == "rls-statement-invariant-helper-work":
            passed = True
            for name, row in rows.items():
                direct, wrapped = row["direct"], row["wrapped"]
                old = reference[name]["direct"]
                minimum = number(contract["min_direct"][name])
                passed &= (reference[name]["wrapped"] is None
                           and all(value == old[field] for field, value in direct.items() if field != "execution_ms")
                           and direct["exact"] is wrapped["exact"] is True and direct["result"] == wrapped["result"]
                           and direct["server_version"] == wrapped["server_version"]
                           and minimum <= number(direct["calls"]) <= minimum + number(contract["planning_allowance"][name])
                           and wrapped["calls"] == contract["wrapped_calls"][name]
                           and wrapped["loops"] == contract["wrapped_loops"].get(name)
                           and direct["loops"] == contract["direct_loops"].get(name))
        elif suite == "versioned-compression-verdict-reuse":
            passed = True
            for name, row in rows.items():
                fresh, memo = row["fresh"], row["memo"]
                retained = memo["retention"]
                entries, stored_bytes = contract["budgets"][name]
                passed &= (reference[name]["memo"] is None
                           and all(value == reference[name]["fresh"][field]
                                   for field, value in fresh.items() if field != "elapsed_ns")
                           and all(memo[field] == fresh[field] for field in contract["parity"])
                           and memo["requests"] == memo["exact"] == memo["permitted"]
                           and number(memo["compressor_input_bytes"]) <= number(fresh["compressor_input_bytes"])
                           and number(memo["elapsed_ns"]) > 0 and number(fresh["elapsed_ns"]) > 0
                           and [fresh["compression_calls"], memo["compression_calls"]] == contract["calls"][name]
                           and [retained[field] for field in contract["counters"]] == contract["expected"][name]
                           and number(retained["entries"]) <= number(entries)
                           and number(retained["bytes"]) <= number(stored_bytes))
        elif suite == "prefix-only-compression-transfer":
            for name, row in rows.items():
                old = reference[name]
                if (old["prefix"] is not None or number(old["raw_bytes"]) != number(row["raw_bytes"])
                        or any(value != old["full"][field] for field, value in row["full"].items() if field != "median_ns")
                        or not all(result["stable"] is result["exact"] is result["allowed"] is True
                                   and number(result["bytes"]) <= number(row["raw_bytes"])
                                   and result["samples"] == contract["repetitions"] and number(result["median_ns"]) > 0
                                   for result in (row["full"], row["prefix"]))):
                    raise ValueError("invalid matched compression control")
            calibration = [rows[name] for name in contract["calibration"]]
            full_saved = sum(number(row["raw_bytes"]) - number(row["full"]["bytes"]) for row in calibration)
            probe_saved = sum(number(row["raw_bytes"]) - number(row["prefix"]["bytes"]) for row in calibration)
            full_work = sum(number(row["full"]["compressor_input_bytes"]) for row in calibration)
            probe_work = sum(number(row["prefix"]["compressor_input_bytes"]) for row in calibration)
            passed = (100 * probe_saved >= number(contract["training_retention_percent"]) * full_saved
                      and 100 * probe_work <= number(contract["training_input_percent"]) * full_work
                      and all(100 * (number(rows[name]["raw_bytes"]) - number(rows[name]["prefix"]["bytes"]))
                              >= number(contract["holdout_retention_percent"])
                              * (number(rows[name]["raw_bytes"]) - number(rows[name]["full"]["bytes"]))
                              for name in contract["holdout"]))
        elif suite == "bounded-audit-history-frontier":
            passed = True
            for name, row in rows.items():
                calls, old = row["calls"], reference[name]["calls"]
                expected = {"offline-discovery-git-diff": "frozen-check-failed"} if name in contract["edited"] else {}
                passed &= (row["result"] == reference[name]["result"] and row["result"]["issues"] == expected
                           and old["extensions"] == 0 and number(row["elapsed_us"]) > 0)
                if name in contract["ordinary"]:
                    passed &= calls == old
                else:
                    passed &= (calls["initial"] == old["initial"] == 1
                               and calls["initial_rows"] == old["initial_rows"] == contract["initial_size"]
                               and calls["blobs"] == old["blobs"] and calls["extensions"] == 1
                               and 1 <= calls["frontier_tips"] <= contract["max_frontier"])
                    if name in contract["fallback"]:
                        passed &= calls["extension_rows"] == 0 and calls["native"] == old["native"]
                    else:
                        passed &= (0 < calls["extension_rows"] <= contract["max_extension"]
                                   and old["native"] - calls["native"] >= contract["min_saved_native"]
                                   and calls["native"] == int(name in contract["edited"]))
        elif suite == "offline-discovery-git-diff":
            passed = True
            for name, row in rows.items():
                old = reference[name]
                passed &= row["transports"] == row["pack_growth"] == 0
                if name in contract["cold"]:
                    passed &= (row["git_started"] is True and row["changes"] is None
                               and row["error"] == contract["local_error"]
                               and old["changes"] == contract["complete_changes"] and old["error"] is None
                               and old["transports"] > 0 and old["pack_growth"] > 0)
                else:
                    passed &= row == old and row["changes"] == contract["preserved"].get(name)
        elif suite == "offline-audit-git-object-access":
            passed = True
            for name, row in rows.items():
                old = reference[name]
                checked = old["result"]["checked"]
                passed &= (old["result"]["pass_"] is True and row["result"]["checked"] == checked
                           and row["git_started"] is (name != "quick")
                           and row["pack_growth"] == row["transports"] == 0)
                if name in contract["cold"]:
                    expected = {f"fixture-{index}": "frozen-check-failed" for index in range(checked)}
                    passed &= (row["result"]["pass_"] is False and row["result"]["issues"] == expected
                               and old["transports"] > 0 and old["pack_growth"] > 0)
                else:
                    passed &= row == old and row["result"]["pass_"] is True
        elif suite == "audit-shared-pinned-blobs":
            passed = True
            for name, row in rows.items():
                current, old = row["commands"], reference[name]["commands"]
                expected = ({"offline-http-validator-replay": contract["issues"][name]}
                            if name in contract["issues"] else {})
                passed &= (row["report"] == reference[name]["report"] and row["report"]["issues"] == expected
                           and current["other"] == old["other"] and current["fault_requested"] == 0
                           and number(row["elapsed_us"]) > 0 and old["info"] == old["packed_calls"] == 0)
                if name in {"small", "quick"}:
                    passed &= current == old
                elif name in contract["fallback"]:
                    passed &= current["batch"] == old["batch"] + int(name == "contents-unavailable") and current["info"] == 1
                elif name == "limited-budget":
                    passed &= (current["info"] == 1 and 1 < current["batch"] <= old["batch"] + 1
                               and current["packed_calls"] == 1 and 0 < current["packed_output_bytes"]
                               <= contract["small_budget"] + 128 * current["packed_objects"])
                else:
                    passed &= (current["info"] == current["batch"] == current["packed_calls"] == 1
                               and old["batch"] >= contract["min_legacy_batches"] and current["packed_objects"] > 0)
        elif suite == "worker-local-http-validator":
            seeded = rows["seeded"]
            passed = (reference["seeded"]["seen"] == 0 and reference["stress"] is None
                      and rows["invalid"] == reference["invalid"] == contract["invalid"]
                      and seeded["seen"] == seeded["matches"] == seeded["trials"] == contract["trials"]
                      and rows["stress"] == contract["stress"]
                      and all(rows[key] == dict(ordinary=reference[key]["ordinary"], error=None,
                                               example=expected, oracle=True, unchanged=True)
                              and reference[key]["error"] == contract["legacy_error"]
                              for key, expected in contract["examples"].items()))
        elif suite == "offline-http-validator-replay":
            passed = (all(item is None for item in reference.values())
                      and rows["seeded"]["trials"] == rows["seeded"]["matches"] == contract["trials"]
                      and rows["invalid"] == contract["invalid"] and rows["stress"] == contract["stress"]
                      and all(rows[key] == dict(same=True, oracle=True, http=True if key in contract["http"] else None,
                                                summary=value) for key, value in contract["examples"].items()))
        elif suite == "bounded-first-read-http-validator":
            passed = True
            for key, row in rows.items():
                late, early, retained = (row[arm] for arm in ("late", "early", "retained"))
                passed &= (set(row) == {"late", "early", "retained"} and reference[key] == dict(late=late, early=early)
                           and retained["expected_headers"] is True
                           and all(retained[field] == late[field] == early[field] for field in contract["parity"])
                           and retained["publication_renders"] == retained["publication_hashes"] == 0
                           and [retained[field] for field in ("renders", "hashes")] == contract["counts"][key]
                           and [retained["metadata"][field] for field in contract["metadata"]] == contract["targets"][key]
                           and retained["metadata"]["peak"] <= contract["capacities"].get(key, 8))
        elif suite == "conditional-payload-work-transfer":
            passed = True
            for key, row in rows.items():
                fresh, late, early = (row[arm] for arm in ("fresh", "late", "early"))
                passed &= (set(row) == {"fresh", "late", "early"} and reference[key] == {"fresh": fresh}
                           and late["received_bytes"] == early["received_bytes"]
                           and (late["received_bytes"] < fresh["received_bytes"] if key in contract["shrinks"]
                                else late["received_bytes"] == fresh["received_bytes"])
                           and all(values["visible_digest"] == fresh["visible_digest"]
                                   and values["expected_headers"] is True
                                   and all(values[metric] == fresh[metric]
                                           for metric in ("publications", "requests", "requests_denied"))
                                   and [values[field] for field in contract["counts"]] == contract["targets"][key][arm]
                                   for arm, values in row.items()))
        elif suite == "combined-response-token-residual":
            passed = (reference["seeded"]["matches"] == 0
                      and rows["seeded"]["trials"] == rows["seeded"]["matches"] == contract["trials"]
                      and all(item["ordinary"] == reference[key]["ordinary"] and item["unchanged"] is True
                              and item["error"] == contract["errors"].get(key)
                              and (key in contract["errors"] or (item["partial"] is True
                                   and [item["counts"], item["derived"], item["bounded"]] == contract["expected"][key]))
                              for key, item in rows.items() if key != "seeded"))
        elif suite == "partial-token-quota-bounds":
            seeded = rows["seeded"]
            passed = (reference["seeded"]["ran"] == 0
                      and seeded["trials"] == seeded["ran"] == seeded["correct"] == contract["trials"]
                      and all(row["available"] is True and reference[key]["available"] is False
                              and row["unchanged"] is True
                              and row["error"] == reference[key]["error"] == contract["errors"].get(key)
                              and (key in contract["errors"] or (row["ordinary"] == reference[key]["ordinary"]
                                   and row["meters"] == contract["targets"][key]
                                   and row["derived"] == contract["zeros"].get(key, [])
                                   and row["write_total"] == contract["writes"].get(key)
                                   and row["decisions"] == contract["decisions"].get(key)))
                              for key, row in rows.items() if key != "seeded"))
        elif suite == "cache-retention-cost-inversion":
            matched = [rows[key] for key in contract["comparable_with_savings"]]
            passed = (rows == reference and all(row["correct"] is True for row in rows.values())
                      and all(row["observed"][1] < row["observed"][0]
                              and row["direction"] in {"same", "lower"} for row in matched)
                      and any(row["direction"] == "lower" for row in matched)
                      and all(rows[key]["direction"] == "unknown" for key in ("missing-transfer", "stale-storage")))
        elif suite == "paired-net-value-scenarios":
            passed = all(row["legacy"] == reference[key]["legacy"] and (
                row["error"] == contract["errors"][key] if key in contract["errors"] else
                row["correct"] is True and row["target"] == contract["targets"][key]) for key, row in rows.items())
        elif suite == "incomplete-candidate-evidence":
            passed = (all(row["status"] == contract["statuses"][key] and (
                row["unchanged"] is True if row["status"] == "invalid" else
                row["shallow"] is True and row["deep"] is True and row["checked"] == 1)
                for key, row in rows.items()) and rows["audit-relabel"]["mismatch"] == "frozen-check-failed"
                and rows["archive-inconclusive"]["archived"] is True
                and all(reference[key]["status"] == rows[key]["status"] for key in ("positive", "rejected"))
                and reference["unavailable-candidate"]["status"] == "rejected")
        elif suite == "ignore-infeasible-scheduling-options":
            passed = (all(number(row["groups"]) <= 4095 and number(row["value"]) >= number(reference[key]["value"])
                          and (row["correct"] == row["count"] == 60 if key == "seeded" else row["correct"] is True)
                          for key, row in rows.items())
                      and all(rows[key]["value"] == value for key, value in contract["expected"].items())
                      and all(rows[key] == reference[key] for key in contract["unchanged"])
                      and rows["large"]["groups"] == 0
                      and number(rows["time-trap"]["value"]) > number(reference["time-trap"]["value"]))
        elif suite == "bounded-multi-order-scheduling":
            passed = (all(len(rows[key]) == len(reference[key]) and all(
                new["valid"] is True and new["best"] == old["best"] and number(new["value"]) >= number(old["value"])
                and (new["combinations"] == 0 if key != "small" else all(
                    new[field] == old[field] for field in ("value", "ids", "combinations")))
                for new, old in zip(rows[key], reference[key])) for key in rows)
                and all(rows[key][0]["value"] == value for key, value in contract["expected"].items())
                and len(rows["holdout"]) == 40 and sum(number(new["value"]) > number(old["value"])
                    for new, old in zip(rows["holdout"], reference["holdout"])) >= contract["gain_cases"])
        elif suite == "shared-static-route-traces":
            passed = all([row["source_reads"], row["edge_walks"]] == contract["effort"][key]
                         and (row["error"] == contract["invalid"][key] if key in contract["invalid"] else
                              row["error"] == reference[key]["error"] and row["digest"] == reference[key]["digest"])
                         for key, row in rows.items())
        elif suite == "exact-policy-boundary":
            passed = all(set(row) == {"ordinary", "restricted"}
                         and row["ordinary"] == row["restricted"]
                         and row["ordinary"]["state"] == contract["expected"][key]
                         and row["ordinary"]["displayed"] == reference[key]["ordinary"]["displayed"]
                         and (key not in contract["unchanged"] or row["ordinary"]["digest"] ==
                              reference[key]["ordinary"]["digest"])
                         for key, row in rows.items())
        elif suite == "ambleout-archived-routes":
            passed = all(row["kind"] == "observability" and row["coverage"] == "partial"
                         and row["admits_billing"] is False
                         and [row[field] for field in ("status", "quantities")] == contract["expected"][key]
                         and (key == "wrong-window" or row["quantities"][:2] ==
                              [reference[key]["total"], reference[key]["grouped"]])
                         for key, row in rows.items())
        elif suite == "exact-planning-order":
            passed = all(set(row) == {"ordinary", "tight", "restricted"}
                         and all(result["values"] == contract["expected"][key]
                                 and result["digest"] == row["ordinary"]["digest"] for result in row.values())
                         and (key not in contract["unchanged"] or row["ordinary"]["digest"] ==
                              reference[key]["ordinary"]["digest"])
                         for key, row in rows.items())
        elif suite == "decimal-input-bounds":
            passed = all(set(row) == {"default", "tight", "restricted"}
                         and all(value == contract["expected"][key] for value in row.values())
                         and (key not in contract["unchanged"] or row == reference[key])
                         for key, row in rows.items())
        elif suite == "net-value-precision":
            passed = all(set(row) == {"standard", "tight", "restricted"}
                         and all(value["values"] == contract["expected"][key]
                                 and value["digest"] == row["standard"]["digest"] for value in row.values())
                         and (key not in contract["unchanged"] or row["standard"]["digest"] ==
                              reference[key]["standard"]["digest"])
                         for key, row in rows.items())
        elif suite == "bounded-audit-ancestry":
            passed = all(row["report"] == reference[key]["report"]
                         and row["history_calls"] == (0 if key in contract["simple"] else 1)
                         and (row["git_calls"] == reference[key]["git_calls"] if key in contract["simple"]
                              else row["git_calls"] == reference[key]["git_calls"] + 1
                              if key in contract["fallback"] else 2 * row["git_calls"] <= reference[key]["git_calls"])
                         for key, row in rows.items())
        elif suite == "lazy-rsi-write-backends":
            expected = contract["reference"]
            passed = all(row["code"] == contract["exit_codes"][key] and row["saved"] is (key == "record")
                         and row["modules"] == contract["modules"].get(key, []) and row["escaped"] is False
                         and (row["missing_module_error"] is True if key == "blocked-record"
                              else row["digest"] == reference[expected.get(key, key)]["digest"])
                         for key, row in rows.items())
        elif suite == "specific-memory-priority":
            passed = all(number(row["bytes"]) <= number(contract["max_bytes"])
                         and (row["digest"] == reference[key]["digest"] if key in contract["unchanged"]
                              else row["id"] == contract["ids"][key] if key in contract["ids"]
                              else row["contains_manual"] is True)
                         for key, row in rows.items())
        elif suite == "schedule-memory":
            passed = all(row["ids"] == contract["ids"][key] and row["disclosed"] is False
                         and number(row["bytes"]) <= number(contract["max_bytes"])
                         and (row["digest"] == reference[key]["digest"] if key in contract["unchanged"]
                              else row["tags"] == contract["tags"][key])
                         for key, row in rows.items())
        elif suite == "route-rank-tail":
            passed = all(row["ordinary"] == reference[key]["ordinary"]
                         and [row[field] for field in ("direction", "bounds", "ranking")] == contract["expected"][key]
                         for key, row in rows.items())
        elif suite == "route-change-bounds":
            passed = all(row["safe"] is True and [row[field] for field in ("status", "result", "routes", "blockers")]
                         == contract["expected"][key] for key, row in rows.items())
            passed &= reference["shift"]["zero_imputed"] == [[1, -700], [2, 200], [3, 600]]
        elif suite == "vercel-group-attribution":
            passed = all(row["safe"] is True and [row[field] for field in ("status", "totals", "groups", "mismatches")]
                         == contract["expected"][key]
                         and (row["totals"] is None or row["mismatches"]
                              or row["totals"][0] == reference[key]["legacy_total"])
                         for key, row in rows.items())
        elif suite == "vercel-beta-schedules":
            passed = all(row["beta"] == contract["links"].get(key, [])
                         and row["schedules"] == contract["schedules"].get(key)
                         and row["sdk"] == (["scheduler.ts"] if key == "sdk" else [])
                         and row["private_services"] == ({"api/jobs/work.ts": ["postgres", "vercel"]}
                                                        if key == "private-ready" else {})
                         and row["leaked"] is False
                         and all(row[field] == reference[key][field] for field in ("legacy", "reads"))
                         for key, row in rows.items())
        elif suite == "static-cron-attribution":
            passed = all(row["linked"] == contract["links"].get(key, [])
                         and row["jobs"] == contract["jobs"].get(key)
                         and row["traces"] == {target: [config] for config, target in row["linked"]}
                         and row["leaked"] is False
                         and all(row[field] == reference[key][field] for field in ("reads", "brief_digest"))
                         for key, row in rows.items())
        elif suite == "measured-output-match":
            passed = all(row["code"] == contract["codes"][key] and row["leaked"] is False
                         and row["signals"] == contract["matches"].get(key)
                         and (row["code"] == 2 or row["unchanged_digest"] == reference[key]["unchanged_digest"])
                         for key, row in rows.items())
        elif suite == "batch-budget-state":
            passed = all([row["effort"]["reads"], row["effort"]["writes"]] == contract["effort"][key]
                         and all(row[field] == reference[key][field] for field in ("quality", "admitted", "error"))
                         for key, row in rows.items())
        elif suite == "batched-admissions":
            passed = all(row["writes"] == contract["writes"][key]
                         and row["ledger"] == contract["ledgers"].get(key, reference[key]["ledger"])
                         and row["error"] is (reference[key]["error"] or key == "invalid-batches")
                         and all(row[field] == reference[key][field] for field in ("outcomes", "counts"))
                         for key, row in rows.items())
        elif suite == "policy-clock":
            passed = all(row["digest"] == row["stable_digest"] == reference[key]["stable_digest"]
                         and row["reads"] == contract["reads"][key] and row["status"] == contract["status"][key]
                         for key, row in rows.items())
        elif suite == "cache-invalidation":
            passed = all(row["observed"] == reference[key]["expected"] and row["quality"] == reference[key]["quality"]
                         and (row["quality"] is None or all(
                             (item["stale"] > 0) == (item["output"] != item["expected"])
                             for item in row["quality"]))
                         for key, row in rows.items())
        elif suite == "cache-capacity-replay":
            passed = all(row["observed"] == reference[key]["expected"] and row["echoed_key"] is False
                         for key, row in rows.items())
        elif suite == "javascript-iteration":
            passed = all(row["calls"] == reference[key]["calls"]
                         and row["repeated"] is contract["repeated"][key]
                         and (len(row["lines"]) <= len(reference[key]["lines"]) if key in contract["limitations"]
                              else row["lines"] == ([1] if row["repeated"] else []))
                         for key, row in rows.items())
        elif suite == "selected-policy-scenario":
            passed = all(row["quotes"] == contract["quotes"][key]
                         and all(row[field] == reference[key][field] for field in ("code", "digest"))
                         for key, row in rows.items())
        elif suite == "meter-only-policy":
            passed = all([row["reads"], row["quotes"]] == contract["effort"][key]
                         and all(row[field] == reference[contract["reference"].get(key, key)][field]
                                 for field in ("code", "digest"))
                         for key, row in rows.items())
        elif suite == "consistent-pricing-clock":
            passed = all(row["clock_reads"] == contract["expected_reads"][key]
                         and row["digest"] == row["stable_digest"] == reference[key]["stable_digest"]
                         for key, row in rows.items())
        elif suite == "sensitivity-quote-effort":
            passed = all(row["quotes"] == reference[key]["expected_quotes"]
                         and row["digest"] == reference[key]["digest"] and row["independent"] is True
                         for key, row in rows.items())
        elif suite == "weekday-anomaly":
            passed = all(row["observed"] == reference[key]["expected"]
                         and row["ordinary"] is reference[key]["ordinary"]
                         and row["unchanged_digest"] == reference[key]["unchanged_digest"]
                         for key, row in rows.items())
        elif suite == "lazy-rsi-verification":
            passed = all(row["output_sha256"] == reference[key]["output_sha256"] and row["code"] == 0
                         and 2 * number(row["main_bytes"]) <= number(reference[key]["main_bytes"])
                         and row["verifier_loaded"] is (key == "deep-audit") for key, row in rows.items())
        elif suite == "weekday-validation":
            passed = True
            for key, row in rows.items():
                prior = reference[key]
                expected_error = prior["expected_error"]
                passed &= (row["same_default"] is True and row["status"] == prior["expected_status"]
                           and row["actual"] == prior["actual"] and number(row["default_error"]) == number(prior["default_error"])
                           and decimal_or_none(row["observed_error"]) == decimal_or_none(expected_error))
                if row["status"] == "qualified":
                    holdout = row["holdout"]
                    ordinary = number(holdout["ordinary_error"])
                    passed &= holdout["days"] == 7 and ordinary > 0 and 5 * number(holdout["weekday_error"]) <= 4 * ordinary
        elif suite == "diff-entrypoint-impact":
            passed = all(row["observed"] == reference[key]["expected"] and row["reads"] == reference[key]["reads"]
                         for key, row in rows.items())
        elif suite == "shared-allowance":
            passed = (all(all(row["observed"].get(field) == value
                              for field, value in reference[key]["expected"].items()) for key, row in rows.items())
                      and rows["standalone"]["observed"]["digest"] == reference["standalone"]["observed"]["digest"])
        elif suite == "progress-summary":
            passed = (all(row["observed"] == reference[key]["expected"]
                          and row["state_bytes"] == reference[key]["state_bytes"] for key, row in rows.items())
                      and 10 * number(rows["historical"]["summary_bytes"]) <= number(reference["historical"]["state_bytes"]))
        elif suite == "deep-log-audit":
            passed = number(rows["full-log"]["verification"]["git_calls"]) > 0
            edited = {"changed-digest", "changed-metric", "unknown-suite"}
            for key, row in rows.items():
                prior = reference[key]["quick"]["result"]
                verified = row["verification"]["result"]
                expected = (dict(prior, pass_=False, issues={"focus-scan": "frozen-check-failed"})
                            if key in edited else prior)
                passed &= (row["quick"]["result"] == prior and number(row["quick"]["git_calls"]) == 0
                           and verified == expected)
        elif suite == "paced-retry":
            passed = True
            for key, row in rows.items():
                prior = reference[key]["baseline"]
                before, after = row["baseline"], row["candidate"]
                passed &= (all(before[field] == prior[field] for field in prior)
                           and all(after[field] == value for field, value in reference[key]["expected"].items())
                           and all(after[field] == prior[field]
                                   for field in ("first_time", "status", "total", "reservations", "action")))
        elif suite == "ambleout-route-graph":
            prior = reference["old-canonical"]
            passed = all(rows["old-canonical"][field] == prior[field]
                         for field in ("routes", "application_commit", "source_files", "scan_skipped"))
            for key, row in rows.items():
                updated = key != "old-canonical"
                expected = protocol["revisions"]["updated" if updated else "before"]
                routes = row["routes"]
                passed &= (commit_hash(row["application_commit"]).startswith(expected)
                           and set(routes) == set(prior["routes"]) and number(row["scan_skipped"]) == 0
                           and all(route["dynamic_signal"] is (key != "updated-canonical")
                                   and bool(route["signal_lines"]) is route["dynamic_signal"]
                                   and route["postgres"] is True and route["truncated"] is False
                                   for route in routes.values()))
        elif suite == "python-relative-imports":
            passed = all(row["observed"] == reference[key]["expected"]
                         and all(row[field] == reference[key][field]
                                 for field in ("reads", "findings", "providers", "truncated"))
                         for key, row in rows.items())
        elif suite == "unpriced-paths":
            no_catalog = {"measured-pass", "measured-failure", "measured-cost", "meter-only-forecast", "unavailable-catalog"}
            passed = all(row["reads"] == (0 if key in no_catalog else reference[key]["reads"])
                         and all(row[field] == reference["measured-pass" if key == "unavailable-catalog" else key][field]
                                 for field in ("code", "digest"))
                         for key, row in rows.items())
        elif suite == "lean-cli-startup":
            passed = all(set(row["modules"]) < set(reference[key]["modules"])
                         and all(row[field] == reference[key][field]
                                 for field in ("code", "artifact_sha256", "output_sha256"))
                         for key, row in rows.items())
        elif suite == "paired-scenario-frontier":
            passed = all(row["observed"] == reference[key]["expected"]
                         and row["without_pairing"] == reference[key]["without_pairing"] for key, row in rows.items())
        elif suite in {"reused-evidence-time", "measured-window-match", "guided-memory", "interval-frontier", "checkpoint-lifecycle", "bounded-archive",
                       "supabase-egress-split", "cloudflare-offline-import",
                       "route-meter-trace", "additive-windows", "concurrent-recording", "evidence-log-audit"}:
            passed = all(row["observed"] == reference[key]["expected"] for key, row in rows.items())
        elif suite == "stale-meter-observation":
            passed = all(row["observed"] == reference[key]["expected"]
                         and row["warning"] == reference[key]["expected_warning"]
                         and all(row[field] == reference[key][field] for field in (
                                 "digest", "status", "has_current", "current_estimate", "budget"))
                         for key, row in rows.items())
        elif suite == "memory-outcomes":
            passed = (rows["default-selection"]["digest"] == reference["default-selection"]["digest"]
                      and all(row["ids"] == reference[key]["expected"]
                              and set(row["outcomes"]) <= set(reference[key]["statuses"])
                              and len(row["outcomes"]) == len(row["ids"]) <= reference[key]["limit"]
                              for key, row in rows.items() if key != "default-selection"))
        elif suite == "python-iteration-fanout":
            passed = all(row["counts"] == reference[key]["counts"]
                         and row["observed"] == reference[key]["expected"]
                         and row["unbounded"] == reference[key]["unbounded"] for key, row in rows.items())
        elif suite == "bounded-sqlite-hints":
            passed = True
            controls = {"stale-hint": (1, 1), "restart": (1, 0), "wrong-operation": (0, 1)}
            for key, row in rows.items():
                prior, before, after = reference[key]["baseline"], row["baseline"], row["candidate"]
                writes, probes = number(after["writes"]), number(after["probes"])
                passed &= number(after["peak_hints"]) <= 32 and before["writes"] == prior["writes"]
                if key in controls:
                    passed &= before["status"] == after["status"] == prior["status"] and (writes, probes) == controls[key]
                else:
                    passed &= before["quality"] == after["quality"] == prior["quality"]
                if key == "replay-heavy":
                    passed &= 2 * writes <= number(before["writes"]) and probes > 0
                if key == "all-fresh":
                    passed &= writes == number(before["writes"]) and probes == 0
        elif suite == "sqlite-replay-fast-path":
            passed = True
            for key, row in rows.items():
                prior, before, after = reference[key]["baseline"], row["baseline"], row["candidate"]
                baseline_writes, writes, probes = map(number, (before["writes"], after["writes"], after["probes"]))
                passed &= (before["quality"] == after["quality"] == prior["quality"]
                           and baseline_writes == number(prior["writes"])
                           and (2 * writes <= baseline_writes if key == "replay-heavy" else True)
                           and (10 * (writes + probes) <= 11 * baseline_writes if key == "all-fresh" else True))
        elif suite == "shared-budget-crossing":
            passed = True
            for key, row in rows.items():
                prior = reference[key]
                quotes, before = number(row["quotes"]), number(prior["quotes"])
                passed &= (row["output_sha256"] == prior["output_sha256"] and row["budget"] == prior["budget"]
                           and (0 < quotes < before if key in {"steady", "unbilled-variation", "already-reached"}
                                else quotes == before))
        elif suite == "legacy-baseline":
            passed = all(row["observed"] == reference[key]["expected"] for key, row in rows.items())
        elif suite == "batch-evidence-inputs":
            historic = rows["historical-reports"]
            prior = reference["historical-reports"]
            passed = (historic.keys() == prior.keys()
                      and all(row["decision"] == prior[key]["decision"]
                              and number(row["git_calls"]) < number(prior[key]["git_calls"])
                              for key, row in historic.items())
                      and all(row["decision"] == "invalid" for key, row in rows.items()
                              if key != "historical-reports"))
        elif suite == "relative-git-inventory":
            passed = all(row["paths"] == reference[key]["expected"]
                         and number(row["processes"]) == (reference[key]["processes"]
                                                          if reference[key]["expected"] is None else 3)
                         for key, row in rows.items())
        elif suite == "brief-graph-effort":
            passed = any(item["brief"]["resolutions"] for item in reference.values())
            for key, row in rows.items():
                prior, brief = reference[key], row["brief"]
                passed = bool(passed and number(brief["resolutions"]) == 0
                              and number(brief["source_reads"]) <= number(prior["brief"]["source_reads"])
                              and brief["digest"] == prior["brief"]["digest"]
                              and all(row["full"][field] == prior["full"][field]
                                      for field in ("digest", "source_reads", "resolutions")))
        elif suite == "ambleout-demand":
            passed = all(row["requests"] == reference[key]["requests"]
                         and row["absolute"] == reference[key]["absolute"] == [False, True]
                         and row["observed_status"] == reference[key]["expected_status"]
                         for key, row in rows.items())
        elif suite == "policy-demand-match":
            passed = True
            for key, row in rows.items():
                observed, expected = dict(row["observed"]), reference[key]["expected"]
                observed["result"] = decimal_or_none(observed["result"])
                passed &= observed == expected
        elif suite == "focused-coverage":
            passed = True
            for key, row in rows.items():
                prior, focused = reference[key], row["focused"]
                passed &= (focused["reasons"] == focused["brief_reasons"] == prior["expected"]
                           and row["full"] == prior["full"]
                           and all(focused[field] == prior["focused"][field] for field in ("reads", "digest")))
        elif suite == "evidence-provenance":
            passed = all(row["observed"] == reference[key]["expected"] for key, row in rows.items())
        elif suite == "sweep-effort":
            passed = True
            for key, row in rows.items():
                prior = reference[key]
                count, baseline_count = number(row["quotes"]), number(prior["quotes"])
                passed &= (row["output_sha256"] == prior["output_sha256"] and row["error"] == prior["error"]
                           and (count == baseline_count if key in {"changing-baseline", "mismatched-demand"}
                                else 0 < count < baseline_count))
        elif suite == "concurrent-revision":
            passed = True
            for key, row in rows.items():
                direct, candidate = reference[key]["direct"], row["candidate"]
                before, after = number(direct["source_reads"]), number(candidate["source_reads"])
                passed &= (row["direct"] == direct and direct["correct"] is True and candidate["correct"] is True
                           and candidate["output"] == direct["output"]
                           and number(candidate["scope_queries"]) == number(direct["scope_queries"])
                           and number(candidate["peak_entries"]) <= 8 and number(candidate["peak_inflight"]) <= 8
                           and (after < before if key in {"warm", "update-during-read"} else after <= before))
        elif suite == "bounded-planning":
            passed = (all(number(row["candidate"]) == number(reference[key]["oracle"])
                          and number(row["seconds_used"]) <= number(reference[key]["seconds"])
                          and number(row["tokens_used"]) <= number(reference[key]["tokens"])
                          and len(row["choice_ids"]) == len(set(row["choice_ids"])) <= reference[key]["limit"]
                          and row["selection"] == ("greedy" if key == "large-queue" else "bounded-exact")
                          for key, row in rows.items())
                      and any(number(row["candidate"]) > number(reference[key]["baseline"])
                              for key, row in rows.items() if key != "large-queue")
                      and rows["large-queue"]["choice_ids"] == reference["large-queue"]["baseline_choices"])
        elif suite == "bounded-authority":
            passed = True
            for key, row in rows.items():
                frozen, candidate = reference[key], row["candidate"]
                passed &= (row["direct"] == frozen["direct"] and row["individual"] == frozen["individual"]
                           and candidate["wrong"] == 0 and number(candidate["peak"]) <= 32
                           and candidate["origin"] == frozen["expected_origin"]
                           and candidate["authority"] == frozen["expected_authority"]
                           and candidate["direct_fallback"] == frozen["expected_fallback"]
                           and row["reads_at_equal_unit_cost"] == candidate["origin"] + candidate["authority"])
        else:
            passed = True
            for key, row in rows.items():
                baseline_reads = reference[key]["direct"]["origin_reads"]
                revision = row["revision"]
                passed &= (row["direct"] == reference[key]["direct"] and row["ttl"] == reference[key]["ttl"]
                           and revision["mismatches"] == 0 and number(revision["peak_entries"]) <= 16
                           and number(revision["revision_reads"]) == baseline_reads
                           and number(row["reads_with_remote_revision"]) == number(revision["origin_reads"]) + baseline_reads
                           and (number(revision["origin_reads"]) < baseline_reads if key == "warm"
                                else number(revision["origin_reads"]) == baseline_reads))
    if evidence["passed"] != passed or evidence["candidate_dirty"] is not False:
        raise ValueError("record a consistent report from a clean tracked revision")
    return passed
