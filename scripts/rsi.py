#!/usr/bin/env python3
"""Plan and record bounded Frugal experiments, retrieve lessons, and calculate net value."""

import argparse
from contextlib import closing, contextmanager
from decimal import Decimal, localcontext
import hashlib
from io import BytesIO
from itertools import combinations
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import MAX_INPUT, ONE, ZERO, as_json, currency_code, decode_json, identifier, load, number, versioned

LESSON_STATUSES = ("conditional", "hypothesis", "rejected", "validated")
HYPOTHESIS_STATUSES = ("accepted", "rejected", "inconclusive", "queued")


def is_hex_digest(value, length):
    return isinstance(value, str) and len(value) == length and all(char in "0123456789abcdef" for char in value)


def load_state(path):
    state = versioned(load(path))
    hypotheses = state["hypotheses"]
    if not isinstance(hypotheses, dict) or len(hypotheses) > 64:
        raise ValueError("state supports up to 64 current hypotheses")
    for key, entry in hypotheses.items():
        identifier(key)
        if entry["status"] not in HYPOTHESIS_STATUSES:
            raise ValueError("invalid hypothesis status")
    return state


def summary(state):
    counts = dict.fromkeys(HYPOTHESIS_STATUSES, 0)
    by_report = {}
    for key, entry in state["hypotheses"].items():
        status = entry["status"]
        counts[status] += 1
        if status == "queued":
            continue
        checksum = entry.get("evidence_sha256")
        report_id = ("artifact", checksum) if is_hex_digest(checksum, 64) else ("decision", key)
        observed = by_report.setdefault(report_id, set())
        if entry.get("experiment_elapsed_ms") is not None:
            observed.add(number(entry["experiment_elapsed_ms"]))
    duration = [next(iter(values)) for values in by_report.values() if len(values) == 1]
    with localcontext() as context:
        context.prec = 64
        known_elapsed = sum(duration, ZERO) if duration else None
    result = dict(version=1, counts=counts, recorded_elapsed_ms=known_elapsed, recorded_runs=len(duration),
                  missing_elapsed=len(by_report) - len(duration))
    reused = sum(counts.values()) - counts["queued"] - len(by_report)
    conflicts = sum(len(values) > 1 for values in by_report.values())
    if reused:
        result["reused_decisions"] = reused
    if conflicts:
        result["conflicting_durations"] = conflicts
    return result


def plan(state, seconds, tokens, limit):
    seconds = number(seconds)
    tokens = number(tokens)
    if not 1 <= limit <= 10:
        raise ValueError("limit must be 1–10")
    ranked = []
    deferred = {}
    for key, entry in state["hypotheses"].items():
        if entry["status"] != "queued":
            continue
        estimate = entry["estimate"]
        risk = estimate["risk"]
        scope = number(estimate["generalisability"])
        confidence = number(estimate["confidence"])
        if scope > ONE or confidence > ONE or risk not in {"low", "medium", "high"}:
            raise ValueError("invalid planning estimates")
        expense = number(estimate["experiment_usd"])
        experiment_seconds = number(estimate["seconds"])
        experiment_tokens = number(estimate["tokens"])
        # Information value can justify investigation even when plausible direct savings are small.
        opportunity = (number(estimate["impact_usd"]) * confidence * scope
                       + number(estimate["information_usd"]))
        effort = number(estimate["implementation_usd"]) + number(estimate["effort_usd"])
        score = opportunity - effort - expense - number(estimate["risk_usd"])
        if risk == "high" or expense:
            deferred[key] = "needs-review-or-paid-authorization"
        elif score <= ZERO:
            deferred[key] = "estimated-value-does-not-cover-cost"
        elif experiment_seconds == ZERO:
            raise ValueError("experiments require a positive time budget")
        else:
            ranked.append((score / experiment_seconds, key, score, experiment_seconds, experiment_tokens))
    ranked.sort(key=lambda item: (-item[0], item[1]))
    short_queue = len(ranked) <= 12
    selected = select_experiments(ranked, seconds, tokens, limit, short_queue)
    selected_ids = {item[1] for item in selected}
    deferred.update({item[1]: "session-cap" for item in ranked if item[1] not in selected_ids})
    choices = [dict(id=key, hypothesis=state["hypotheses"][key]["hypothesis"],
                    estimated_value_usd=score, seconds=duration, tokens=context)
               for _, key, score, duration, context in selected]
    return dict(choices=choices, deferred=deferred,
                remaining_seconds=seconds - sum(item[3] for item in selected),
                remaining_tokens=tokens - sum(item[4] for item in selected),
                selection="bounded-exact" if short_queue else "greedy",
                basis="planning estimates", stop=not choices)


def select_experiments(ranked, seconds, tokens, limit, short_queue):
    selected = []
    time_left, context_left = seconds, tokens
    for item in ranked:
        _, _, _, duration, context = item
        if len(selected) == limit:
            break
        if duration <= time_left and context <= context_left:
            selected.append(item)
            time_left -= duration
            context_left -= context
    if not short_queue or len(selected) == len(ranked):
        return selected

    best = sum(item[2] for item in selected)
    feasible_items = [item for item in ranked if item[3] <= seconds and item[4] <= tokens]
    for size in range(1, min(limit, len(feasible_items)) + 1):
        for group in combinations(feasible_items, size):
            value = sum(item[2] for item in group)
            if (value > best and sum(item[3] for item in group) <= seconds
                    and sum(item[4] for item in group) <= tokens):
                best, selected = value, group
    return selected


def retrieve(knowledge, tags, limit, *, statuses=()):
    if not 1 <= limit <= 10:
        raise ValueError("limit must be 1–10")
    tags = {identifier(tag) for tag in tags}
    statuses = set(statuses)
    if statuses.difference(LESSON_STATUSES):
        raise ValueError("unknown lesson status")
    entries = versioned(knowledge)["entries"]
    if len(entries) > 64:
        raise ValueError("keep at most 64 active lessons")
    matches = []
    for name, item in entries.items():
        identifier(name)
        if statuses and item["status"] not in statuses:
            continue
        overlap = tags.intersection(item["tags"])
        if overlap:
            matches.append((-len(overlap), name, item))
    return [dict(id=name, **item) for _, name, item in sorted(matches)[:limit]]


PROVIDER_TOPICS = {
    "vercel": ("vercel",), "cloudflare": ("cloudflare",), "supabase": ("database", "supabase"),
    "postgres": ("database",), "hosted-cache": ("caching",), "object-storage": ("storage", "bandwidth"),
    "background-jobs": ("reliability",), "ai-api": ("ai",),
}
FINDING_TOPICS = {
    "loop-query": ("analysis", "database"), "wildcard-select": ("database", "bandwidth"),
    "network-timer": ("traffic", "overhead"), "dynamic-page": ("caching", "architecture"),
    "cache-bypass": ("caching", "freshness"), "unbounded-loop": ("reliability", "overhead"),
    "provider-call": ("ai",), "image-transform": ("caching", "bandwidth"),
}


def retrieve_from_scan(knowledge, report, tags, limit, *, statuses=()):
    versioned(report)
    scope = report.get("scope")
    if scope not in {"repository", "changed-files", "static-imports"}:
        raise ValueError("guided retrieval requires a scan or trace report")
    providers = report.get("services" if scope == "static-imports" else "providers")
    findings = report.get("findings")
    if not isinstance(providers, (dict, list)) or not isinstance(findings, list):
        raise ValueError("expected provider and finding evidence")
    topics = set(tags)
    for provider in providers:
        if isinstance(provider, str):
            topics.update(PROVIDER_TOPICS.get(provider, ()))
    for finding in findings[:8]:
        rule = finding.get("rule") if isinstance(finding, dict) else None
        if isinstance(rule, str):
            topics.update(FINDING_TOPICS.get(rule, ()))
    return dict(tags=sorted(topics), lessons=retrieve(knowledge, topics, limit, statuses=statuses))


def net_value(document):
    versioned(document)
    currency = currency_code(document["currency"])
    kind = document["kind"]
    if kind not in {"measured", "projected"} or not document["scope"] or not document["period"]:
        raise ValueError("record the evidence kind, common scope and time horizon")

    def interval(value):
        if value is None:
            return None
        low, high = number(value["low"]), number(value["high"])
        if low > high:
            raise ValueError("financial interval is reversed")
        return low, high

    overhead = document["overhead"]
    components = {"operating", "experiment", "implementation", "maintenance"}
    if set(overhead) != components:
        raise ValueError("explicitly include all overhead components; use null for unknown")
    costs = [interval(overhead[key]) for key in sorted(components)]
    before, after = interval(document["baseline"]), interval(document["candidate"])
    result = dict(currency=currency, kind=kind, scope=document["scope"], period=document["period"],
                  gross=None, overhead=None, net=None, decision="measure")
    if before is None or after is None:
        return result
    gross = before[0] - after[1], before[1] - after[0]
    result["gross"] = dict(zip(("low", "high"), gross))
    if any(cost is None for cost in costs):
        return result
    burden = tuple(sum(side, ZERO) for side in zip(*costs))
    net = gross[0] - burden[1], gross[1] - burden[0]
    result["overhead"] = dict(zip(("low", "high"), burden))
    result["net"] = dict(zip(("low", "high"), net))
    result["decision"] = "candidate-positive" if net[0] > ZERO else "stop" if net[1] <= ZERO else "measure"
    return result


BASELINE_FREE_SUITES = {"forecast", "regime-confirmation"}
HISTORICAL_BASELINES = {
    "diff-scan": "6f7ee518db26e7d51bf33f53daed9ff3a56082e7",
    "context": "8050bebbfebc0873e4c142d0a1a93885e9bdef22",
}
SUITES = {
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


def git(*args, input=None):
    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(ROOT), *args],
                                   stderr=subprocess.DEVNULL, timeout=15, input=input)


def frozen_blobs(revisions):
    if any(not revision or any(char in revision for char in "\n\r\0") for revision in revisions):
        raise ValueError("invalid frozen evidence path")
    batch = ("\n".join(revisions) + "\n").encode("ascii")
    output = BytesIO(git("cat-file", "--batch", input=batch))
    blobs = []
    for _ in revisions:
        header = output.readline(128).split()
        if len(header) != 3 or header[1] != b"blob":
            raise ValueError("frozen evidence input is unavailable")
        size = int(header[2])
        if not 0 <= size <= MAX_INPUT:
            raise ValueError("frozen evidence input exceeds size limit")
        content = output.read(size)
        if len(content) != size or output.read(1) != b"\n":
            raise ValueError("received incomplete frozen evidence input")
        blobs.append(content)
    if output.read(1):
        raise ValueError("received unexpected frozen evidence input")
    return blobs


def commit_hash(value):
    if not is_hex_digest(value, 40):
        raise ValueError("experiment revisions require full commit hashes")
    return value


def verify_revision(anchor, baseline, candidate):
    candidate = commit_hash(candidate)
    if git("cat-file", "-t", candidate).strip() != b"commit":
        raise ValueError("candidate must name a commit")
    parent = anchor
    if baseline is not None:
        parent = commit_hash(baseline)
        if anchor != parent:
            git("merge-base", "--is-ancestor", anchor, parent)
    git("merge-base", "--is-ancestor", parent, candidate)


def verdict(state, evidence, entry=None):
    versioned(evidence)
    entry = entry or {}
    anchor = commit_hash(entry.get("protocol_anchor", state["protocol_anchor"]))
    if evidence["protocol_anchor"] != anchor:
        raise ValueError("report uses a different protocol anchor")
    suite = evidence["suite"]
    protocol_path, runner = SUITES[suite]
    historical_baseline = HISTORICAL_BASELINES.get(suite)
    baseline = historical_baseline or entry.get("baseline_commit")
    verify_revision(historical_baseline or anchor, None if historical_baseline else baseline,
                    evidence.get("candidate_base"))
    pinned_paths = (protocol_path, runner)
    revisions = [f"{anchor}:{path}" for path in pinned_paths]
    if suite not in BASELINE_FREE_SUITES:
        baseline = commit_hash(baseline)
        revisions.append(f"{baseline}:rsi/evidence/{suite}-baseline.json")
    protocol_bytes, runner_bytes, *baseline_blobs = frozen_blobs(revisions)
    digest = hashlib.sha256()
    for path, pinned in zip(pinned_paths, (protocol_bytes, runner_bytes)):
        if pinned != (ROOT / path).read_bytes():
            raise ValueError("protocol or runner changed; begin a reviewed protocol revision")
        digest.update(pinned)
    if digest.hexdigest() != evidence["protocol_digest"]:
        raise ValueError("report fingerprint does not match the pinned evaluation")
    protocol = load(ROOT / protocol_path)
    contract = protocol["suites"][suite]
    rows = evidence["rows"]
    if set(rows) != set(contract["scenarios"]) or type(evidence["passed"]) is not bool:
        raise ValueError("report must contain a complete paired experiment")
    ratio = number(contract.get("max_ratio", 1))
    baseline_report = json.loads(baseline_blobs[0]) if baseline_blobs else None
    if historical_baseline and baseline_report["protocol_anchor"] != anchor:
        raise ValueError("historical baseline uses a different protocol anchor")
    reference = baseline_report["rows"] if baseline_report is not None else None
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


def report_path(path):
    try:
        artifact = path.resolve()
    except RuntimeError as error:
        raise ValueError("invalid evidence path") from error
    if artifact.parent != ROOT.resolve() / "rsi/evidence" or artifact.suffix != ".json":
        raise ValueError("put a reviewed, sanitized report under rsi/evidence")
    return artifact


def report_bytes(path):
    if not path.is_file():
        raise OSError("evidence requires a regular file")
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise OSError("evidence requires a regular file")
        return stream.read(MAX_INPUT + 1)


def audit(state, *, verify=False):
    issues = {}
    checked = 0
    for key, entry in state["hypotheses"].items():
        if entry["status"] not in {"accepted", "rejected"}:
            continue
        checked += 1
        problem = audit_decision(entry, state if verify else None)
        if problem is not None:
            issues[key] = problem
    return dict(version=1, checked=checked, issues=issues, pass_=not issues)


def audit_decision(entry, verification_state):
    expected = entry.get("evidence_sha256")
    if not is_hex_digest(expected, 64):
        return "invalid-checksum"
    try:
        artifact = report_path(ROOT / entry["evidence"])
    except (KeyError, OSError, TypeError, ValueError):
        return "invalid-artifact-path"
    try:
        content = report_bytes(artifact)
    except OSError:
        return "unavailable-artifact"
    if hashlib.sha256(content).hexdigest() != expected:
        return "checksum-mismatch"
    try:
        evidence = versioned(decode_json(content))
    except (TypeError, ValueError, UnicodeError, RecursionError):
        return "invalid-artifact"
    expected_pass = entry["status"] == "accepted"
    if not matches_recorded_decision(entry, evidence):
        return "decision-mismatch"
    if verification_state is not None:
        try:
            if verdict(verification_state, evidence, entry) is not expected_pass:
                return "frozen-check-failed"
        except (OSError, KeyError, TypeError, ValueError, AttributeError, subprocess.SubprocessError):
            return "frozen-check-failed"
    return None


def matches_recorded_decision(entry, evidence):
    if (evidence.get("passed") is not (entry["status"] == "accepted")
            or evidence.get("candidate_dirty") is not False or evidence.get("suite") != entry.get("suite")):
        return False
    elapsed = entry.get("experiment_elapsed_ms")
    try:
        return elapsed is None or number(elapsed) == number(evidence.get("elapsed_ms"))
    except ValueError:
        return False


@contextmanager
def writable_state(path):
    path = path.resolve()
    lock_path = path.with_name(f".{path.name}.lock")
    # Hold a local SQLite write reservation without storing any experiment data in the lock file.
    with closing(sqlite3.connect(lock_path, timeout=4, isolation_level=None)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        yield path


def replace_document(path, document):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(as_json(document) + "\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def record(path, key, artifact):
    with writable_state(path) as target:
        return record_locked(target, key, artifact)


def record_locked(path, key, artifact):
    state = load_state(path)
    entry = state["hypotheses"][identifier(key)]
    if entry["status"] != "queued":
        raise ValueError("this experiment already has a decision")
    artifact = report_path(artifact)
    content = report_bytes(artifact)
    evidence = decode_json(content)
    if entry["suite"] != evidence["suite"]:
        raise ValueError("report does not match the hypothesis suite")
    entry["status"] = "accepted" if verdict(state, evidence, entry) else "rejected"
    entry["evidence"] = artifact.relative_to(ROOT).as_posix()
    entry["evidence_sha256"] = hashlib.sha256(content).hexdigest()
    entry["experiment_elapsed_ms"] = number(evidence["elapsed_ms"])
    replace_document(path, state)
    return dict(id=key, status=entry["status"], evidence=entry["evidence"])


def archive(path, kind, keys):
    keys = [identifier(key) for key in keys]
    if not 1 <= len(keys) <= 10 or len(set(keys)) != len(keys):
        raise ValueError("select 1–10 distinct archive entries")
    if kind not in {"decision", "lesson"}:
        raise ValueError("unknown archive collection")
    collection = "hypotheses" if kind == "decision" else "entries"
    path = path.resolve()
    relative = path.relative_to(ROOT.resolve()).as_posix()
    with writable_state(path) as target:
        commit = commit_hash(git("rev-parse", "--verify", "HEAD^{commit}").decode().strip())
        base, = frozen_blobs([f"{commit}:{relative}"])
        committed = versioned(decode_json(base))[collection]
        document = versioned(load(target))
        current = document[collection]
        selected = [current[key] for key in keys]
        if any(item != committed.get(key) for key, item in zip(keys, selected)):
            raise ValueError("archive entries must be committed and unchanged")
        if kind == "decision":
            verify_archive_artifacts(commit, selected)
        elif any(item["status"] not in LESSON_STATUSES for item in selected):
            raise ValueError("invalid lesson status")
        for key in keys:
            del current[key]
        replace_document(target, document)
    return dict(version=1, kind=kind, archived=keys, commit=commit, path=relative)


def verify_archive_artifacts(commit, entries):
    revisions = []
    for entry in entries:
        if entry["status"] not in {"accepted", "rejected"}:
            raise ValueError("archive only completed decisions")
        artifact = Path(entry["evidence"])
        if artifact.parent != Path("rsi/evidence") or artifact.suffix != ".json":
            raise ValueError("archive requires a committed evidence artifact")
        revisions.append(f"{commit}:{artifact.as_posix()}")
    for entry, content in zip(entries, frozen_blobs(revisions)):
        if hashlib.sha256(content).hexdigest() != entry["evidence_sha256"]:
            raise ValueError("archive evidence checksum differs from the committed artifact")
        if not matches_recorded_decision(entry, versioned(decode_json(content))):
            raise ValueError("committed artifact differs from the recorded decision")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=ROOT / "rsi/state.json")
    commands = parser.add_subparsers(dest="command", required=True)
    schedule = commands.add_parser("plan")
    schedule.add_argument("--seconds", type=int, default=30)
    schedule.add_argument("--tokens", type=int, default=4000)
    schedule.add_argument("--limit", type=int, default=3)
    commands.add_parser("summary", help="summarize recorded outcomes and experiment durations")
    memory = commands.add_parser("retrieve")
    memory.add_argument("tags", nargs="*")
    memory.add_argument("--from-scan", type=Path, help="choose topics from a saved scan or trace")
    memory.add_argument("--limit", type=int, default=3)
    memory.add_argument("--status", action="append", choices=LESSON_STATUSES, default=[],
                        help="include lessons of this status; repeat to combine statuses")
    evaluation = commands.add_parser("record")
    evaluation.add_argument("id")
    evaluation.add_argument("report", type=Path)
    review = commands.add_parser("audit", help="check the saved decision log and artifact checksums")
    review.add_argument("--verify", action="store_true", help="also reapply the frozen acceptance checks")
    retention = commands.add_parser("archive", help="archive selected entries already preserved in Git")
    retention.add_argument("kind", choices=("decision", "lesson"))
    retention.add_argument("keys", nargs="+")
    value = commands.add_parser("value")
    value.add_argument("document", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "plan":
            result = plan(load_state(args.state), args.seconds, args.tokens, args.limit)
        elif args.command == "summary":
            result = summary(load_state(args.state))
        elif args.command == "retrieve":
            if not args.tags and args.from_scan is None:
                raise ValueError("supply lesson tags or a scan report")
            knowledge = load(ROOT / "rsi/knowledge.json")
            if args.from_scan is not None:
                result = retrieve_from_scan(knowledge, load(args.from_scan), args.tags, args.limit, statuses=args.status)
            else:
                result = retrieve(knowledge, args.tags, args.limit, statuses=args.status)
        elif args.command == "record":
            result = record(args.state, args.id, args.report)
        elif args.command == "audit":
            result = audit(load_state(args.state), verify=args.verify)
        elif args.command == "archive":
            path = args.state if args.kind == "decision" else ROOT / "rsi/knowledge.json"
            result = archive(path, args.kind, args.keys)
        else:
            result = net_value(load(args.document))
    except (OSError, KeyError, TypeError, ValueError, AttributeError, sqlite3.Error, subprocess.SubprocessError) as error:
        print(f"frugal-rsi: invalid or unavailable input ({type(error).__name__})", file=sys.stderr)
        return 2
    print(as_json(result))
    return 1 if args.command == "audit" and not result["pass_"] else 0


if __name__ == "__main__":
    sys.exit(main())
