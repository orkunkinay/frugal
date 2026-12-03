#!/usr/bin/env python3
"""Local Frugal commands. See --help for automation entry points."""

import argparse
from collections import Counter
from decimal import DecimalException
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import as_json, load, versioned


def cli():
    parser = argparse.ArgumentParser(description="Discover, model, and test infrastructure budgets.")
    commands = parser.add_subparsers(dest="command", required=True)

    inventory = commands.add_parser("scan", help="inspect a repository without running it")
    inventory.add_argument("repo", type=Path, nargs="?", default=Path("."))
    inventory.add_argument("--base", help="compare working tree with this Git commit")
    inventory.add_argument("--focus", action="store_true", help="with --base, read changed files only")
    output = inventory.add_mutually_exclusive_group()
    output.add_argument("--json", action="store_true", help="emit full graph and findings")
    output.add_argument("--brief", type=int, metavar="N", help="emit compact JSON with up to N findings (1–20)")
    inventory.add_argument("--compact", action="store_true", help="emit one-line JSON; combine with --brief to limit findings")

    dependencies = commands.add_parser("trace", help="trace a static entrypoint to possible billable services")
    dependencies.add_argument("repo", type=Path)
    dependencies.add_argument("entrypoint", nargs="+", help="1–16 route files relative to the scanned directory")
    dependencies.add_argument("--max-depth", type=int, default=8)
    dependencies.add_argument("--max-files", type=int, default=80)

    effects = commands.add_parser("impact", help="find entrypoints connected to changed files")
    effects.add_argument("repo", type=Path)
    effects.add_argument("--base", required=True)
    effects.add_argument("--max-depth", type=int, default=8)
    effects.add_argument("--max-files", type=int, default=160)

    estimates = commands.add_parser("estimate", help="price a workload and its scenarios")
    estimates.add_argument("workload")
    estimates.add_argument("--no-sensitivity", action="store_true")

    projection = commands.add_parser("forecast", help="project cumulative measurements")
    projection.add_argument("series")

    headroom = commands.add_parser("schedule-headroom", help="find starts that fit phased work within peak capacity")
    headroom.add_argument("workload")

    serial = commands.add_parser("schedule-one-worker", help="find one nonoverlapping schedule for all supplied jobs")
    serial.add_argument("workload")

    peaks = commands.add_parser("bound-peaks", help="bound shared peaks from aligned component extrema")
    peaks.add_argument("trace")

    daily = commands.add_parser("check-daily-quota", help="bound per-day operation counts across reported UTC windows")
    daily.add_argument("usage")

    publication = commands.add_parser("check-route-publication", help="check a route catalog against an independent inventory")
    publication.add_argument("publication")

    bill_change = commands.add_parser("attribute-bill-change", help="split modeled bill changes into usage and tariffs")
    bill_change.add_argument("comparison")
    bill_change.add_argument("--pricing", help="JSON price profile overrides for both historical tariff sets")

    marginal = commands.add_parser("marginal-price", help="bound the price of adding usage within a billing cycle")
    marginal.add_argument("request")

    storage = commands.add_parser("replay-r2-storage", help="estimate Standard R2 storage from daily peak footprints")
    storage.add_argument("trace")

    lifetimes = commands.add_parser("replay-r2-lifetimes", help="compare lifetime storage commitments by R2 class")
    lifetimes.add_argument("cohorts")

    observability = commands.add_parser("replay-observability", help="model accepted logs and retained queryable bytes")
    observability.add_argument("cohorts")

    durable = commands.add_parser("replay-durable-duration", help="compare Durable Object billable wall-clock spans")
    durable.add_argument("trace")

    durable_requests = commands.add_parser("rate-durable-requests", help="project Durable Object request equivalents")
    durable_requests.add_argument("counts")

    queues = commands.add_parser("replay-queue-operations", help="bound billed queue operations from message cohorts")
    queues.add_argument("cohorts")

    image_widths = commands.add_parser("replay-image-widths", help="compare responsive width and delivery trade-offs")
    image_widths.add_argument("workload")

    cache = commands.add_parser("replay-cache", help="model origin work at different LRU cache sizes")
    cache.add_argument("trace")

    revalidation = commands.add_parser("replay-revalidation", help="compare payload transfer and work behind conditional responses")
    revalidation.add_argument("trace")

    coalescing = commands.add_parser("replay-coalescing", help="compare sharing overlapping origin work with standalone requests")
    coalescing.add_argument("trace")

    batches = commands.add_parser("replay-batches", help="compare FIFO batch formation under per-job wait limits")
    batches.add_argument("trace")

    gate = commands.add_parser("check", help="evaluate a versioned financial policy")
    gate.add_argument("policy")
    gate.add_argument("candidate")
    gate.add_argument("--baseline")
    gate.add_argument("--kind", choices=["measured", "projected"], required=True)
    gate.add_argument("--scenario", default="expected")

    paired = commands.add_parser("compare-workloads", help="compare projected bills at matched demand")
    paired.add_argument("baseline")
    paired.add_argument("candidate")
    paired.add_argument("--sweep", help="versioned axis and sample values for a break-even sweep")
    paired.add_argument("--shared-usage", help="unchanged usage sharing billing allowances with both variants")
    paired.add_argument("--conditional-delta", action="store_true", help="bound a difference when common charges are unknown")
    paired.add_argument("--demand", action="append", required=True, help="matching usage metric; repeat as needed")

    meter_demand = commands.add_parser("compare-meter-demand", help="find exact modeled price ranges across whole demand")
    meter_demand.add_argument("comparison")
    meter_demand.add_argument("--rounding-segments", type=int, help="bound the number of rounded price stretches to refine")

    usage_bounds = commands.add_parser("quote-usage-bounds", help="bound charges from reviewed usage intervals")
    usage_bounds.add_argument("measurement")
    usage_bounds.add_argument("--require-within", action="store_true", help="fail unless priced bounds establish budget compliance")

    interaction_screen = commands.add_parser("suggest-interaction-pairs", help="screen model assumptions for joint sensitivity")
    interaction_screen.add_argument("workload")
    interaction_screen.add_argument("--limit", type=int, default=3)
    interaction_screen.add_argument("--prune-inactive", action="store_true", help="omit price reasons when the tariff branch cannot change")

    budget_reading = commands.add_parser("budget-reading-threshold", help="find meter readings that settle a modeled budget")
    budget_reading.add_argument("measurement")
    budget_reading.add_argument("--meter", required=True)
    budget_reading.add_argument("--first", type=int, required=True)
    budget_reading.add_argument("--last", type=int, required=True)

    for command in (estimates, projection, gate, paired, marginal, usage_bounds, interaction_screen, budget_reading,
                    meter_demand):
        command.add_argument("--pricing", help="JSON price profile overrides")
        command.add_argument("--as-of", help="evaluate pricing and exception age on YYYY-MM-DD")

    cdn_capacity = commands.add_parser("inspect-vercel-cdn-capacity", help="check published Flat Rate CDN capacity")
    cdn_capacity.add_argument("workload")
    cdn_capacity.add_argument("--as-of", help="evaluate the dated schedule on YYYY-MM-DD")

    import_vercel = commands.add_parser("import-vercel", help="normalize offline Vercel Metrics exports")
    import_vercel.add_argument("exports")

    attribution = commands.add_parser("attribute-vercel", help="match reviewed Vercel route metrics to a total")
    attribution.add_argument("exports")

    attribution_delta = commands.add_parser("compare-vercel-attribution", help="bound changes in grouped Vercel usage")
    attribution_delta.add_argument("comparison")

    traffic_mix = commands.add_parser("compare-traffic-mix", help="separate workload mix from resource use per request")
    traffic_mix.add_argument("comparison")

    import_cloudflare = commands.add_parser("import-cloudflare", help="normalize offline Workers Analytics estimates")
    import_cloudflare.add_argument("export")

    import_d1 = commands.add_parser("import-cloudflare-d1", help="normalize redacted D1 statement row counts")
    import_d1.add_argument("export")

    import_durable = commands.add_parser("import-cloudflare-durable", help="normalize offline Durable Object Analytics")
    import_durable.add_argument("export")

    import_durable_sql = commands.add_parser("import-cloudflare-durable-sql", help="normalize redacted SQLite cursor counters")
    import_durable_sql.add_argument("export")

    import_queues = commands.add_parser("import-cloudflare-queues", help="normalize offline Queues Analytics estimates")
    import_queues.add_argument("export")

    import_r2 = commands.add_parser("import-r2-operations", help="classify offline Cloudflare R2 action estimates")
    import_r2.add_argument("export")

    import_r2_access = commands.add_parser("import-r2-access-log", help="summarize redacted Cloudflare R2 access log observations")
    import_r2_access.add_argument("export")

    realtime = commands.add_parser("rate-supabase-realtime", help="combine message deliveries and project connection peaks")
    realtime.add_argument("evidence")

    import_supabase = commands.add_parser("import-supabase", help="split reviewed Supabase dashboard egress")
    import_supabase.add_argument("export")

    import_plan = commands.add_parser("import-postgres-plan", help="summarize an offline PostgreSQL JSON plan")
    import_plan.add_argument("export")
    import_plan.add_argument("--measurement", action="store_true", help="export executed plan counters for measured checks")

    import_tokens = commands.add_parser("import-token-usage", help="reconcile reviewed text inference token counters")
    import_tokens.add_argument("export")
    import_tokens.add_argument("--format", choices=("reviewed", "anthropic-messages", "openai-responses"), default="reviewed")
    import_tokens.add_argument("--bounds", action="store_true", help="derive missing token quantities and bounds from reported totals")
    import_tokens.add_argument("--partitions", action="store_true", help="preserve disjoint reported totals in addition to token bounds")

    coverage = commands.add_parser("reconcile-usage", help="audit usage by exact billing or observability scope")
    coverage.add_argument("manifest")
    coverage.add_argument("--measurement", action="store_true", help="export reconciled usage for measured checks")

    outcome_import = commands.add_parser("import-outcome-counters", help="reconcile reviewed cumulative outcome counters")
    outcome_import.add_argument("export")

    compare = commands.add_parser("frontier", help="compare feasible architecture alternatives")
    compare.add_argument("alternatives")

    guard = commands.add_parser("generate-guard", help="generate a standalone Python governor")
    guard.add_argument("config")
    guard.add_argument("output", help="path to a new Python file")
    return parser


def pricing_profiles(override):
    from engine.cost import prices

    return prices(load(ROOT / "pricing" / "catalog.json"), load(override) if override else None)


def run(args):
    if args.command == "scan":
        from engine.discovery import scan

        if args.brief is not None:
            return scan(args.repo, args.base, focus=args.focus, brief=args.brief), 0
        result = scan(args.repo, args.base, focus=args.focus)
        if args.json or args.compact:
            return result, 0
        print(f"Scanned {result['files']} candidate files; {result['skipped']} skipped or unparsed.")
        if result["scope"] == "changed-files":
            print("Changed files only. Provider inventory and graph are partial.")
        if reasons := result.get("review_reasons"):
            print("Review wider effects of changes to:", ", ".join(f"{area} ({count})" for area, count in reasons.items()))
        if result["truncated"]:
            print("Scan hit a traversal or file limit. Scan relevant subdirectories separately.")
        print("Services with static evidence:", ", ".join(result["providers"]) or "none")
        if result["changed_paths"] is not None:
            print(f"Changed paths: {len(result['changed_paths'])}")
        counts = Counter(item["rule"] for item in result["findings"])
        print("Findings:", ", ".join(f"{key} ({n})" for key, n in counts.items()) or "none")
        for item in result["findings"][:20]:
            location = f"{item['path']}:{item['line']}"
            print(f"  {ascii(location)} [{item['confidence']}] {item['evidence']}")
        print("Use --json for the dependency graph, evidence, and validation steps.")
        return None, 0

    if args.command == "trace":
        from engine.discovery import scan
        from engine.trace import trace_many, validate_entrypoints

        entrypoints = args.entrypoint
        validate_entrypoints(entrypoints)
        reports = trace_many(scan(args.repo), entrypoints, max_depth=args.max_depth, max_files=args.max_files)
        if len(entrypoints) == 1:
            return reports[entrypoints[0]], 0
        return dict(version=1, scope="static-imports-batch", traces=reports), 0
    if args.command == "impact":
        from engine.discovery import scan
        from engine.trace import impact

        return impact(scan(args.repo, args.base), max_depth=args.max_depth, max_files=args.max_files), 0
    if args.command == "inspect-vercel-cdn-capacity":
        from engine.vercel_flat_cdn import assess_capacity

        return assess_capacity(load(args.workload), load(ROOT / "pricing/vercel-flat-cdn.json"), args.as_of), 0
    if args.command == "import-vercel":
        from engine.imports import vercel_snapshot

        return vercel_snapshot(load(args.exports)), 0
    if args.command == "attribute-vercel":
        from engine.imports import vercel_attribution

        return vercel_attribution(load(args.exports)), 0
    if args.command == "compare-vercel-attribution":
        from engine.imports import compare_vercel_attribution

        return compare_vercel_attribution(load(args.comparison)), 0
    if args.command == "compare-traffic-mix":
        from engine.mix import decompose_traffic_mix

        return decompose_traffic_mix(load(args.comparison)), 0
    if args.command == "import-cloudflare":
        from engine.imports import cloudflare_snapshot

        return cloudflare_snapshot(load(args.export)), 0
    if args.command == "import-cloudflare-d1":
        from engine.d1 import query_measurement

        return query_measurement(load(args.export)), 0
    if args.command == "import-cloudflare-durable":
        from engine.durable_analytics import analytics_snapshot

        return analytics_snapshot(load(args.export)), 0
    if args.command == "import-cloudflare-durable-sql":
        from engine.durable_sql import cursor_measurement

        return cursor_measurement(load(args.export)), 0
    if args.command == "import-cloudflare-queues":
        from engine.queue_analytics import queue_snapshot

        return queue_snapshot(load(args.export)), 0
    if args.command == "import-r2-operations":
        from engine.r2 import operations_snapshot

        return operations_snapshot(load(args.export)), 0
    if args.command == "import-r2-access-log":
        from engine.r2 import access_log_snapshot

        return access_log_snapshot(load(args.export)), 0
    if args.command == "rate-supabase-realtime":
        from engine.supabase_realtime import rate_realtime

        return rate_realtime(load(args.evidence)), 0
    if args.command == "import-supabase":
        from engine.imports import supabase_snapshot

        return supabase_snapshot(load(args.export)), 0
    if args.command == "import-postgres-plan":
        from engine.postgres_plan import postgres_plan_measurement, summarize_postgres_plan

        importer = postgres_plan_measurement if args.measurement else summarize_postgres_plan
        return importer(load(args.export)), 0
    if args.command == "import-token-usage":
        from engine.token_usage import normalize_anthropic_messages, normalize_openai_responses, normalize_token_usage

        converters = {"reviewed": normalize_token_usage, "anthropic-messages": normalize_anthropic_messages,
                      "openai-responses": normalize_openai_responses}
        return converters[args.format](load(args.export), include_bounds=args.bounds,
                                       include_partitions=args.partitions), 0
    if args.command == "import-outcome-counters":
        from engine.outcome_counters import outcome_measurement

        return outcome_measurement(load(args.export)), 0
    if args.command == "reconcile-usage":
        from engine.reconciliation import reconcile, reconciled_measurement

        aggregator = reconciled_measurement if args.measurement else reconcile
        return aggregator(load(args.manifest)), 0
    if args.command == "frontier":
        from engine.policy import frontier

        return frontier(load(args.alternatives)), 0
    if args.command == "generate-guard":
        from engine.generate import generate

        generate(load(args.config), args.output)
        return dict(version=1, generated=True), 0

    if args.command == "estimate":
        from engine.model import simulate

        profiles = pricing_profiles(args.pricing)
        return simulate(load(args.workload), profiles, args.as_of, sensitivity=not args.no_sensitivity), 0
    if args.command == "compare-workloads":
        from engine.comparison import compare_workloads, sweep_workloads

        profiles = pricing_profiles(args.pricing)
        baseline, candidate = load(args.baseline), load(args.candidate)
        shared = load(args.shared_usage) if args.shared_usage else None
        if args.sweep:
            axis = versioned(load(args.sweep))
            mode = axis.get("mode", "sampled")
            if mode == "exact":
                from engine.matched_affine import exact_sweep_workloads

                if axis.get("apply_to", "both") != "both" or args.conditional_delta:
                    raise ValueError("exact sweeps require matched demand and reviewed account usage")
                return exact_sweep_workloads(baseline, candidate, profiles, args.demand, axis["variable"],
                                              axis["first"], axis["last"], args.as_of, shared_usage=shared,
                                              joint=axis.get("joint", False), rounding_segments=axis.get("rounding_segments")), 0
            if mode != "sampled":
                raise ValueError("sweep mode must be sampled or exact")
            return sweep_workloads(baseline, candidate, profiles, args.demand,
                                   axis["variable"], axis["values"], args.as_of, shared_usage=shared,
                                   conditional_delta=args.conditional_delta,
                                   apply_to=axis.get("apply_to", "candidate")), 0
        return compare_workloads(baseline, candidate, profiles, args.demand, args.as_of, shared_usage=shared,
                                 conditional_delta=args.conditional_delta), 0
    if args.command == "compare-meter-demand":
        from engine.affine_crossover import compare_meter_demand

        return compare_meter_demand(load(args.comparison), pricing_profiles(args.pricing), args.as_of,
                                    rounding_segments=args.rounding_segments), 0
    if args.command == "schedule-headroom":
        from engine.phase_headroom import schedule_headroom

        return schedule_headroom(load(args.workload)), 0
    if args.command == "schedule-one-worker":
        from engine.serial_headroom import schedule_serial

        return schedule_serial(load(args.workload)), 0
    if args.command == "bound-peaks":
        from engine.peak_overlay import bound_peak_overlay

        return bound_peak_overlay(load(args.trace)), 0
    if args.command == "check-daily-quota":
        from engine.daily_quota import daily_quota

        return daily_quota(load(args.usage)), 0
    if args.command == "check-route-publication":
        from engine.route_publication import review_route_publication

        result = review_route_publication(load(args.publication))
        return result, 0 if result["status"] == "pass" else 1
    if args.command == "attribute-bill-change":
        from engine.bill_change import attribute_bill_change

        return attribute_bill_change(load(args.comparison), pricing_profiles(args.pricing)), 0
    if args.command == "forecast":
        from engine.measurement import forecast

        series = versioned(load(args.series))
        profiles = pricing_profiles(args.pricing) if "accounts" in series or args.pricing else None
        return forecast(series, profiles, args.as_of), 0
    if args.command == "suggest-interaction-pairs":
        from engine.interaction_screen import suggest_pairs

        return suggest_pairs(load(args.workload), pricing_profiles(args.pricing), args.as_of,
                             limit=args.limit, prune_inactive=args.prune_inactive), 0
    if args.command == "budget-reading-threshold":
        from engine.usage_quotes import prepare_budget_reading_thresholds

        return prepare_budget_reading_thresholds(load(args.measurement), pricing_profiles(args.pricing),
                                                 args.meter, args.first, args.last, args.as_of), 0
    if args.command == "quote-usage-bounds":
        from engine.usage_quotes import quote_usage_bounds

        result = quote_usage_bounds(load(args.measurement), pricing_profiles(args.pricing), args.as_of,
                                    require_budget=args.require_within)
        status = int(args.require_within and result["budget"]["status"] != "within")
        return result, status
    if args.command == "marginal-price":
        from engine.marginal import marginal_quote

        return marginal_quote(load(args.request), pricing_profiles(args.pricing), args.as_of), 0
    if args.command == "replay-r2-storage":
        from engine.r2_storage import replay_storage

        return replay_storage(load(args.trace)), 0
    if args.command == "replay-r2-lifetimes":
        from engine.r2_lifetimes import lifetime_storage

        return lifetime_storage(load(args.cohorts)), 0
    if args.command == "replay-observability":
        from engine.observability_storage import replay_observability

        return replay_observability(load(args.cohorts)), 0
    if args.command == "replay-durable-duration":
        from engine.durable_duration import replay_duration

        return replay_duration(load(args.trace)), 0
    if args.command == "rate-durable-requests":
        from engine.durable_requests import rate_requests

        return rate_requests(load(args.counts)), 0
    if args.command == "replay-queue-operations":
        from engine.queue_chunks import replay_queue_operations

        return replay_queue_operations(load(args.cohorts)), 0
    if args.command == "replay-image-widths":
        from engine.image_widths import replay_image_widths

        return replay_image_widths(load(args.workload)), 0
    if args.command == "replay-cache":
        from engine.cache_replay import replay_cache

        return replay_cache(load(args.trace)), 0
    if args.command == "replay-revalidation":
        from engine.http_revalidation import replay_revalidation

        return replay_revalidation(load(args.trace)), 0
    if args.command == "replay-coalescing":
        from engine.coalescing import replay_coalescing

        return replay_coalescing(load(args.trace)), 0
    if args.command == "replay-batches":
        from engine.batching import replay_batches

        return replay_batches(load(args.trace)), 0

    from engine.policy import check, uses_cost

    policy = load(args.policy)
    needs_prices = args.pricing or (args.kind == "projected" and uses_cost(policy))
    profiles = pricing_profiles(args.pricing) if needs_prices else None
    as_of = args.as_of
    if args.kind == "projected" and profiles is not None and as_of is None:
        from engine.cost import pricing_date

        # One local date applies to both prices and the policy exception deadline.
        as_of = pricing_date(None).isoformat()

    def sample(path):
        document = load(path)
        if args.kind == "measured":
            from engine.measurement import measurement

            return measurement(document)
        from engine.model import simulate_scenario

        return simulate_scenario(document, profiles, args.scenario, as_of)

    result = check(policy, sample(args.candidate),
                   sample(args.baseline) if args.baseline else None, as_of)
    result["pass"] = result.pop("pass_")
    return result, 0 if result["pass"] else 1


def main():
    args = cli().parse_args()
    try:
        result, status = run(args)
    except (ValueError, KeyError, AttributeError, TypeError, OSError, UnicodeError, SyntaxError,
            DecimalException, OverflowError, RecursionError) as error:
        # User inputs can contain secrets or control sequences. Avoid echoing raw keys, source, or args.
        safe = str(error) if type(error) is ValueError and type(error).__module__ == "builtins" else ""
        # Only emit validation strings raised by the engine itself.
        module = ""
        traceback = error.__traceback__
        while traceback is not None:
            module = traceback.tb_frame.f_globals.get("__name__", "")
            traceback = traceback.tb_next
        detail = safe if module.startswith(("engine.", "runtime.")) else ""
        print("frugal: invalid input or unavailable resource" + (f" ({detail})" if detail else ""), file=sys.stderr)
        return 2
    if result is not None:
        print(as_json(result, compact=getattr(args, "compact", False)))
    return status


if __name__ == "__main__":
    sys.exit(main())
