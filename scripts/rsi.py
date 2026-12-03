#!/usr/bin/env python3
"""Plan and record bounded Frugal experiments, retrieve lessons, and calculate net value."""

import argparse
from contextlib import contextmanager
from decimal import Context, Decimal, localcontext
import hashlib
from itertools import accumulate, combinations, islice
import os
from pathlib import Path
import stat
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engine.data import MAX_INPUT, ONE, ZERO, as_json, commit_hash, currency_code, decode_json, identifier, is_hex_digest, load, number, versioned

LESSON_STATUSES = ("conditional", "hypothesis", "rejected", "validated")
DECISION_STATUSES = {True: "accepted", False: "rejected", None: "inconclusive"}
HYPOTHESIS_STATUSES = (*DECISION_STATUSES.values(), "queued")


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
    # Three input factors can contribute up to 90 fractional places.
    with localcontext(Context(prec=128)):
        return _plan(state, seconds, tokens, limit)


def _plan(state, seconds, tokens, limit):
    from fractions import Fraction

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
        elif experiment_seconds > seconds or experiment_tokens > tokens:
            deferred[key] = "session-cap"
        else:
            density = Fraction(score) / Fraction(experiment_seconds)
            ranked.append((density, key, score, experiment_seconds, experiment_tokens))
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


def greedy_group(ranked, seconds, tokens, limit):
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
    return selected


def select_large_queue(ranked, seconds, tokens, limit, incumbent):
    from fractions import Fraction

    if limit == 1:
        return [max(ranked, key=lambda item: item[2])]
    by_value = sorted(ranked, key=lambda item: item[2], reverse=True)
    plans = [incumbent, greedy_group(by_value, seconds, tokens, limit)]
    if tokens:
        def value_per_pressure(item):
            _, _, value, duration, context = item
            # Multiply by the opposite budget to compare each resource's share.
            pressure = max(duration * tokens, context * seconds)
            return Fraction(value) / Fraction(pressure)

        by_pressure = sorted(ranked, key=value_per_pressure, reverse=True)
        plans.append(greedy_group(by_pressure, seconds, tokens, limit))
    return max(plans, key=lambda plan: sum(item[2] for item in plan))


def select_bounded_groups(ranked, seconds, tokens, limit, selected):
    """Visit exact-size groups in the original order with safe suffix bounds."""
    best = sum(item[2] for item in selected)
    suffixes = []
    for start in range(len(ranked)):
        suffix = ranked[start:]
        # Bound each dimension independently so a feasible group cannot be pruned.
        suffixes.append((
            list(accumulate(sorted((item[2] for item in suffix), reverse=True))),
            list(accumulate(sorted(item[3] for item in suffix))),
            list(accumulate(sorted(item[4] for item in suffix))),
        ))

    def visit_group(start, need, value, time_left, context_left, group):
        nonlocal best, selected
        if need == 0:
            if value > best:
                best, selected = value, tuple(group)
            return
        values, durations, contexts = suffixes[start]
        if value + values[need - 1] <= best or durations[need - 1] > time_left or contexts[need - 1] > context_left:
            return
        for index in range(start, len(ranked) - need + 1):
            item = ranked[index]
            _, _, score, duration, context = item
            if duration > time_left or context > context_left:
                continue
            group.append(item)
            visit_group(index + 1, need - 1, value + score, time_left - duration, context_left - context, group)
            group.pop()

    for size in range(1, min(limit, len(ranked)) + 1):
        visit_group(0, size, ZERO, seconds, tokens, [])
    return selected


def select_experiments(ranked, seconds, tokens, limit, short_queue):
    selected = greedy_group(ranked, seconds, tokens, limit)
    if not short_queue:
        return select_large_queue(ranked, seconds, tokens, limit, selected)
    if len(selected) == len(ranked):
        return selected
    if len(ranked) >= 8 and limit >= 4:
        return select_bounded_groups(ranked, seconds, tokens, limit, selected)

    best = sum(item[2] for item in selected)
    for size in range(1, min(limit, len(ranked)) + 1):
        for group in combinations(ranked, size):
            value = sum(item[2] for item in group)
            if (value > best and sum(item[3] for item in group) <= seconds
                    and sum(item[4] for item in group) <= tokens):
                best, selected = value, group
    return selected


def fit_lessons(ordered, limit, budget):
    if budget is None:
        return list(islice(ordered, limit))
    if type(budget) is not int or budget < 2:
        raise ValueError("lesson byte budget must be a whole number of at least 2")
    result = []
    remaining = budget - 2
    for lesson in ordered:
        if not remaining:
            break
        # A single-entry ASCII JSON list includes two bytes for its outer brackets.
        # In the full list, newline and separator lengths keep this weight additive.
        weight = len(as_json([lesson])) - 2
        if weight <= remaining:
            result.append(lesson)
            remaining -= weight
        if len(result) == limit:
            break
    return result


def retrieve(knowledge, tags, limit, *, statuses=(), preferred=(), trace_scoped=False,
             evidence_scoped=False, lesson_bytes=None):
    if not 1 <= limit <= 10:
        raise ValueError("limit must be 1–10")
    tags = {identifier(tag) for tag in tags}
    preferred = tags.intersection(preferred)
    statuses = set(statuses)
    if statuses.difference(LESSON_STATUSES):
        raise ValueError("unknown lesson status")
    entries = versioned(knowledge)["entries"]
    if len(entries) > 64:
        raise ValueError("keep at most 64 active lessons")
    prerequisites = []
    if trace_scoped:
        prerequisites.append(("requires_trace_topics", "trace"))
    if evidence_scoped:
        prerequisites.append(("requires_evidence_topics", "guided"))

    def applies(item):
        for field, label in prerequisites:
            if field not in item:
                continue
            required = item[field]
            if not isinstance(required, list) or not 1 <= len(required) <= 8:
                raise ValueError(f"{label} lesson prerequisites require 1–8 topic tags")
            if tags.isdisjoint({identifier(topic) for topic in required}):
                return False
        return True

    matches = []
    for name, item in entries.items():
        identifier(name)
        if statuses and item["status"] not in statuses:
            continue
        if not applies(item):
            continue
        overlap = tags.intersection(item["tags"])
        if overlap:
            matches.append((-len(preferred & overlap), -len(overlap), name, item))
    ordered = (dict(id=name, **item) for _, _, name, item in sorted(matches))
    return fit_lessons(ordered, limit, lesson_bytes)


PROVIDER_TOPICS = {
    "vercel": ("vercel",), "cloudflare": ("cloudflare",), "supabase": ("database", "supabase"),
    "cloudflare-r2": ("cloudflare", "r2", "storage"),
    "cloudflare-observability": ("cloudflare", "observability"),
    "cloudflare-queues": ("cloudflare", "queues"),
    "cloudflare-kv": ("cloudflare", "workers-kv"),
    "cloudflare-d1": ("cloudflare", "d1", "database"),
    "cloudflare-durable-objects": ("cloudflare", "durable-objects"),
    "supabase-log-drain": ("supabase", "supabase-log-drain", "observability"),
    "postgres": ("database",), "hosted-cache": ("caching",), "object-storage": ("storage", "bandwidth"),
    "background-jobs": ("reliability",), "ai-api": ("ai",),
}
METERED_PRODUCT_TOPICS = frozenset((
    "d1", "r2", "observability", "queues", "workers-kv", "durable-objects", "supabase-log-drain", "vercel-images",
))
FINDING_TOPICS = {
    "loop-query": ("analysis", "database"), "wildcard-select": ("database", "bandwidth"),
    "eager-async-gather": ("asyncio", "overhead"),
    "embedded-wildcard-select": ("database", "bandwidth"),
    "exact-row-count": ("database", "overhead"),
    "durable-object-external-gate": ("durable-object-request-gate", "durable-objects", "cloudflare", "reliability"),
    "static-build-fetch": ("next-build-catalog", "architecture"),
    "background-query-polling": ("tanstack-background-polling", "polling", "traffic", "freshness"),
    "network-timer": ("traffic", "overhead"), "dynamic-page": ("caching", "architecture"),
    "cache-bypass": ("caching", "freshness"), "unbounded-loop": ("reliability", "overhead"),
    "provider-call": ("ai",), "nested-model-retry": ("ai", "reliability"), "image-transform": ("caching", "bandwidth"),
}


def schedule_topics(report, scope, providers):
    if "vercel" not in providers:
        return ()

    def config_trace(field):
        values = report.get(field)
        return isinstance(values, list) and any(
            isinstance(path, str) and path.rsplit("/", 1)[-1] == "vercel.json" for path in values[:8])

    def declarations(field):
        rows = report.get(field)
        return isinstance(rows, list) and any(
            isinstance(row, dict) and type(row.get("declared")) is int and row["declared"] > 0
            for row in rows[:8])

    if scope == "static-imports":
        legacy, beta = config_trace("scheduled_by"), config_trace("vercel_scheduled_by")
    else:
        legacy, beta = declarations("cron_jobs"), declarations("vercel_schedules")
        signals = providers.get("vercel") if isinstance(providers, dict) else None
        beta = beta or (isinstance(signals, list) and any(
            isinstance(item, dict) and item.get("kind") == "schedule-sdk" for item in signals[:32]))
    topics = set()
    if legacy:
        topics.update(("scheduling", "legacy-cron"))
    if beta:
        topics.update(("scheduling", "vercel-schedules"))
    return topics


def has_native_image_evidence(report):
    rows = report.get("vercel_image_optimization")
    if not isinstance(rows, list):
        return False
    for row in rows[:64]:
        if not isinstance(row, dict):
            continue
        path, widths = row.get("path"), row.get("widths")
        if (isinstance(path, str) and path.rsplit("/", 1)[-1] == "vercel.json"
                and isinstance(widths, list) and 1 <= len(widths) <= 64
                and all(type(width) is int and width > 0 for width in widths)):
            return True
    return False


def scan_topics(report):
    versioned(report)
    scope = report.get("scope")
    if scope not in {"repository", "changed-files", "static-imports"}:
        raise ValueError("guided retrieval requires a scan or trace report")
    providers = report.get("services" if scope == "static-imports" else "providers")
    findings = report.get("findings")
    if not isinstance(providers, (dict, list)) or not isinstance(findings, list):
        raise ValueError("expected provider and finding evidence")
    topics = set()
    for provider in providers:
        if isinstance(provider, str):
            topics.update(PROVIDER_TOPICS.get(provider, ()))
    schedules = schedule_topics(report, scope, providers)
    topics.update(schedules)
    if scope != "static-imports" and "vercel" in providers and has_native_image_evidence(report):
        topics.update(("images", "vercel-images"))
    contributions = 0
    for finding in islice(findings, 64):
        rule = finding.get("rule") if isinstance(finding, dict) else None
        if not isinstance(rule, str):
            continue
        previous = len(topics)
        topics.update(FINDING_TOPICS.get(rule, ()))
        if len(topics) > previous:
            contributions += 1
            if contributions == 8:
                break
    return topics, schedules


def retrieve_from_scan(knowledge, report, tags, limit, *, statuses=(), per_trace=False, lesson_bytes=None):
    versioned(report)
    scope = report.get("scope")
    if per_trace and scope != "static-imports-batch":
        raise ValueError("per-trace retrieval requires a saved batch trace")
    if scope == "static-imports-batch":
        traces = report.get("traces")
        if not isinstance(traces, dict) or not 1 <= len(traces) <= 16:
            raise ValueError("guided retrieval requires 1–16 saved traces")
        topics, schedules = set(), set()
        trace_topics = {}
        for entrypoint, unit in traces.items():
            if (not isinstance(entrypoint, str) or not isinstance(unit, dict)
                    or unit.get("entrypoint") != entrypoint or unit.get("scope") != "static-imports"):
                raise ValueError("expected an individual trace for each named entrypoint")
            unit_topics, unit_schedules = scan_topics(unit)
            topics.update(unit_topics)
            schedules.update(unit_schedules)
            if per_trace:
                trace_topics[entrypoint] = (unit_topics, unit_schedules)
        if per_trace:
            return retrieve_trace_bundle(knowledge, trace_topics, tags, limit, statuses, topics, lesson_bytes)
    else:
        topics, schedules = scan_topics(report)
    topics.update(tags)
    preferred = set(tags)
    if not tags:
        preferred.update(topics & METERED_PRODUCT_TOPICS)
    if "scheduling" in preferred or (scope == "static-imports" and not tags):
        preferred.update(schedules)
    return dict(tags=sorted(topics),
                lessons=retrieve(knowledge, topics, limit, statuses=statuses, preferred=preferred,
                                 trace_scoped=scope == "static-imports", evidence_scoped=True,
                                 lesson_bytes=lesson_bytes))


def retrieve_trace_bundle(knowledge, trace_topics, tags, limit, statuses, topics, lesson_bytes=None):
    if not 1 <= limit <= 10:
        raise ValueError("limit must be 1–10")
    explicit = set(tags)
    ranked = {}
    lessons = {}
    support = {}
    choices = {}
    for route, (unit_topics, schedules) in trace_topics.items():
        preferred = explicit.union(schedules) if not explicit or "scheduling" in explicit else explicit
        if not explicit:
            preferred.update(unit_topics & METERED_PRODUCT_TOPICS)
        signature = (frozenset(unit_topics | explicit), frozenset(preferred))
        if signature not in ranked:
            answers = retrieve(knowledge, signature[0], 1, statuses=statuses, preferred=signature[1],
                               trace_scoped=True, evidence_scoped=True, lesson_bytes=lesson_bytes)
            ranked[signature] = answers[0] if answers else None
        winner = ranked[signature]
        choices[route] = winner["id"] if winner is not None else None
        if winner is not None:
            key = winner["id"]
            lessons[key] = winner
            support[key] = support.get(key, 0) + 1
    ordered = sorted(support, key=lambda key: (-support[key], key))
    if lesson_bytes is None or len(ordered) <= 1:
        selected = fit_lessons((lessons[key] for key in ordered), limit, lesson_bytes)
    else:
        selected = pack_route_lessons(ordered, lessons, support, limit, lesson_bytes)
    included = {row["id"] for row in selected}
    return dict(tags=sorted(topics | explicit), lessons=selected,
                trace_lessons={route: key if key in included else None for route, key in choices.items()})


def pack_route_lessons(ordered, lessons, support, limit, budget):
    remaining = budget - 2
    weights = [len(as_json([lessons[key]])) - 2 for key in ordered]
    routes = [support[key] for key in ordered]
    greedy = []
    for index, weight in enumerate(weights):
        if weight <= remaining:
            greedy.append(index)
            remaining -= weight
            if len(greedy) == limit:
                break

    coverage = sum(routes[index] for index in greedy)
    if coverage == sum(routes[:limit]):
        return [lessons[ordered[index]] for index in greedy]

    # Each route contributes to one lesson, so the covered counts can be added.
    # Store only the cheapest bundle for each lesson count and route count.
    states = {(0, 0): (0, ())}
    for index, (weight, count) in enumerate(zip(weights, routes, strict=True)):
        for (size, covered), (used, picks) in tuple(states.items()):
            if size == limit or used + weight > budget - 2:
                continue
            key = size + 1, covered + count
            entry = used + weight, (*picks, index)
            if key not in states or entry < states[key]:
                states[key] = entry
    best = max(covered for _, covered in states)
    chosen = greedy if best == coverage else min(
        entry for (_, covered), entry in states.items() if covered == best)[1]
    return [lessons[ordered[index]] for index in chosen]


def net_value(document):
    # The largest accepted amount and the smallest fractional unit fit together.
    with localcontext(Context(prec=64)):
        return _net_value(versioned(document))


def _net_value(document):
    currency = currency_code(document["currency"])
    kind = document["kind"]
    if kind not in {"measured", "projected"} or not document["scope"] or not document["period"]:
        raise ValueError("record the evidence kind, common scope and time horizon")
    metadata = dict(currency=currency, kind=kind, scope=document["scope"], period=document["period"])
    if "scenarios" not in document:
        return dict(metadata, **value_bounds(document))
    if {"baseline", "candidate", "overhead"} & document.keys():
        raise ValueError("supply either a single cost interval or paired scenarios")
    scenarios = document["scenarios"]
    if not isinstance(scenarios, dict) or not 1 <= len(scenarios) <= 20:
        raise ValueError("paired net value requires 1–20 scenarios")
    rows = {}
    for name, item in scenarios.items():
        if not isinstance(item, dict) or set(item) != {"baseline", "candidate", "overhead"}:
            raise ValueError("each scenario requires baseline, candidate and overhead")
        rows[identifier(name)] = value_bounds(item)
    aggregate = {field: envelope([row[field] for row in rows.values()]) for field in ("gross", "overhead", "net")}
    return dict(metadata, **aggregate, decision=value_decision(aggregate["net"]), scenarios=rows)


def envelope(bounds):
    if any(bound is None for bound in bounds):
        return None
    return dict(low=min(bound["low"] for bound in bounds), high=max(bound["high"] for bound in bounds))


def value_decision(net):
    if net is None:
        return "measure"
    return "candidate-positive" if net["low"] > ZERO else "stop" if net["high"] <= ZERO else "measure"


def value_bounds(document):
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
    result = dict(gross=None, overhead=None, net=None, decision="measure")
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
    result["decision"] = value_decision(result["net"])
    return result


def git(*args, input=None):
    from engine.git_access import local_git_environment

    return subprocess.check_output(["git", "--no-replace-objects", "-C", str(ROOT), *args],
                                   stderr=subprocess.DEVNULL, timeout=15, input=input, env=local_git_environment())


def frozen_blobs(revisions):
    from engine.git_evidence import frozen_blobs as read

    return read(revisions, git)


def lookup(path, kind, key, limit):
    from engine.rsi_history import historical_entry

    if not 1 <= limit <= 256 or kind not in {"decision", "lesson"}:
        raise ValueError("history lookup requires a collection and a 1–256 revision limit")
    key = identifier(key)
    collection = "hypotheses" if kind == "decision" else "entries"
    active_statuses = HYPOTHESIS_STATUSES if kind == "decision" else LESSON_STATUSES
    try:
        active = versioned(load(path))[collection].get(key)
    except FileNotFoundError:
        active = None
    result = dict(version=1, id=key, kind=kind)
    if active is not None:
        if not isinstance(active, dict) or active.get("status") not in active_statuses:
            raise ValueError("invalid active record")
        return dict(result, status="active", record=active)
    completed = tuple(DECISION_STATUSES.values()) if kind == "decision" else LESSON_STATUSES
    relative = path.resolve().relative_to(ROOT.resolve()).as_posix()
    entry, history = historical_entry(relative, collection, key, completed, limit, git)
    if entry is None:
        return dict(result, status="unavailable", history=history)
    return dict(result, status="historical", record=entry, history=history)


def retrieve_archived(path, knowledge, tags, limit, *, statuses=(), lesson_bytes=None, revision_limit=32):
    from engine.rsi_history import historical_blobs

    if not 1 <= limit <= 10 or not 1 <= revision_limit <= 256 or not tags:
        raise ValueError("archived retrieval requires tags, a 1–10 result limit and a 1–256 revision limit")
    tags = {identifier(tag) for tag in tags}
    statuses = set(statuses)
    if statuses.difference(LESSON_STATUSES):
        raise ValueError("unknown lesson status")
    active = versioned(knowledge)["entries"]
    if not isinstance(active, dict) or len(active) > 64:
        raise ValueError("keep at most 64 active lessons")
    seen = set(active)
    relative = path.resolve().relative_to(ROOT.resolve()).as_posix()
    snapshots, history, reason = historical_blobs(relative, revision_limit, git)
    matches = []
    incomplete = False
    for commit, content in snapshots:
        if content is None:
            incomplete = True
            break
        history["scanned"] += 1
        try:
            entries = versioned(decode_json(content))["entries"]
            if not isinstance(entries, dict):
                raise ValueError("invalid archived lesson collection")
        except (KeyError, TypeError, ValueError, RecursionError):
            incomplete = True
            break
        for name, item in entries.items():
            if name in seen:
                continue
            seen.add(name)
            try:
                identifier(name)
                if (not isinstance(item, dict) or item.get("status") not in LESSON_STATUSES
                        or not isinstance(item.get("lesson"), str) or not isinstance(item.get("tags"), list)):
                    raise ValueError("invalid archived lesson")
                overlap = tags.intersection(identifier(tag) for tag in item["tags"])
            except ValueError:
                incomplete = True
                continue
            if not overlap or (statuses and item["status"] not in statuses):
                continue
            retained = {key: item[key] for key in ("lesson", "conditions", "evidence") if isinstance(item.get(key), str)}
            matches.append((-len(overlap), name, dict(id=name, status=item["status"], tags=item["tags"],
                                                     historical_commit=commit, **retained)))
    if incomplete:
        reason = "incomplete-local-history"
    elif reason == "not-seen-in-local-history":
        reason = "complete"
    ordered = (item for _, _, item in sorted(matches))
    return dict(version=1, lessons=fit_lessons(ordered, limit, lesson_bytes), history=dict(history, reason=reason))


def verdict(state, evidence, entry=None, *, history=None, blob_reader=None, worktree_pin=None):
    from engine.rsi_verification import verdict as verify

    return verify(state, evidence, entry, root=ROOT, git=git,
                  frozen_blobs=blob_reader if blob_reader is not None else frozen_blobs, history=history,
                  worktree_pin=worktree_pin)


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
    decisions = {key: entry for key, entry in state["hypotheses"].items()
                 if entry["status"] in DECISION_STATUSES.values()}
    history = blob_reader = worktree_pins = None
    prepare = len(decisions) >= 8

    def review(evidence, entry):
        nonlocal prepare, history, blob_reader, worktree_pins
        if prepare:
            from collections import Counter

            from engine.rsi_blob_batch import audit_blob_reader
            from engine.rsi_verification import AuditWorktreePins, audit_history, audit_revision_paths

            prepare = False
            revisions = audit_revision_paths(state, decisions)
            history = audit_history(git, revisions)
            blob_reader = audit_blob_reader(revisions, git, frozen_blobs)
            paths = Counter(revision.partition(":")[2] for revision in revisions)
            worktree_pins = AuditWorktreePins(ROOT, (path for path, count in paths.items() if count > 1))
        return verdict(state, evidence, entry, history=history, blob_reader=blob_reader, worktree_pin=worktree_pins)

    def inspect():
        issues = {}
        for key, entry in decisions.items():
            problem = audit_decision(entry, review if verify else None)
            if problem is not None:
                issues[key] = problem
        return issues

    issues = inspect()
    if worktree_pins is not None and not worktree_pins.still_current():
        worktree_pins = None
        issues = inspect()
    return dict(version=1, checked=len(decisions), issues=issues, pass_=not issues)


def audit_decision(entry, review=None):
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
    if not matches_recorded_decision(entry, evidence):
        return "decision-mismatch"
    if review is not None:
        try:
            outcome = review(evidence, entry)
            if DECISION_STATUSES[outcome] != entry["status"]:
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
    from contextlib import closing
    import sqlite3

    path = path.resolve()
    lock_path = path.with_name(f".{path.name}.lock")
    # Hold a local SQLite write reservation without storing any experiment data in the lock file.
    with closing(sqlite3.connect(lock_path, timeout=4, isolation_level=None)) as lock:
        lock.execute("BEGIN IMMEDIATE")
        yield path


def replace_document(path, document):
    from tempfile import NamedTemporaryFile

    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(as_json(document) + "\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def record(path, key, artifact):
    path = path.resolve()
    key = identifier(key)
    state = load_state(path)
    entry = state["hypotheses"][key]
    if entry["status"] != "queued":
        raise ValueError("this experiment already has a decision")
    artifact = report_path(artifact)
    content = report_bytes(artifact)
    evidence = decode_json(content)
    if entry["suite"] != evidence["suite"]:
        raise ValueError("report does not match the hypothesis suite")
    decision = dict(status=DECISION_STATUSES[verdict(state, evidence, entry)],
                    evidence=artifact.relative_to(ROOT).as_posix(),
                    evidence_sha256=hashlib.sha256(content).hexdigest(),
                    experiment_elapsed_ms=number(evidence["elapsed_ms"]))
    with writable_state(path) as target:
        latest = load_state(target)
        current = latest["hypotheses"].get(key)
        if current is not None and current["status"] != "queued":
            raise ValueError("this experiment already has a decision")
        if (current != entry or ("protocol_anchor" not in entry
                                 and state["protocol_anchor"] != latest["protocol_anchor"])):
            raise ValueError("experiment changed during verification")
        if report_bytes(artifact) != content:
            raise ValueError("report changed during verification")
        current.update(decision)
        replace_document(target, latest)
    return dict(id=key, status=decision["status"], evidence=decision["evidence"])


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
        if entry["status"] not in DECISION_STATUSES.values():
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
    memory.add_argument("--per-trace", action="store_true", help="bundle first-choice lessons from a batch trace")
    memory.add_argument("--limit", type=int, default=3)
    memory.add_argument("--lesson-bytes", type=int, help="cap the standalone serialized lesson list")
    memory.add_argument("--compact", action="store_true", help="emit one-line JSON without changing lesson selection")
    memory.add_argument("--status", action="append", choices=LESSON_STATUSES, default=[],
                        help="include lessons of this status; repeat to combine statuses")
    memory.add_argument("--archived", action="store_true", help="search archived lessons by explicit tags")
    memory.add_argument("--history-limit", type=int, default=32, help="maximum file revisions for archived search")
    evaluation = commands.add_parser("record")
    evaluation.add_argument("id")
    evaluation.add_argument("report", type=Path)
    review = commands.add_parser("audit", help="check the saved decision log and artifact checksums")
    review.add_argument("--verify", action="store_true", help="also reapply the frozen acceptance checks")
    retention = commands.add_parser("archive", help="archive selected entries already preserved in Git")
    retention.add_argument("kind", choices=("decision", "lesson"))
    retention.add_argument("keys", nargs="+")
    recovery = commands.add_parser("lookup", help="find an experiment or lesson by its exact ID")
    recovery.add_argument("kind", choices=("decision", "lesson"))
    recovery.add_argument("id")
    recovery.add_argument("--history-limit", type=int, default=64, help="maximum local file revisions to inspect")
    value = commands.add_parser("value")
    value.add_argument("document", type=Path)
    args = parser.parse_args()
    database_errors = ()
    try:
        if args.command in {"record", "archive"}:
            from sqlite3 import Error

            database_errors = (Error,)
        if args.command == "plan":
            result = plan(load_state(args.state), args.seconds, args.tokens, args.limit)
        elif args.command == "summary":
            result = summary(load_state(args.state))
        elif args.command == "retrieve":
            if args.per_trace and args.from_scan is None:
                raise ValueError("per-trace retrieval requires a saved batch trace")
            if not args.tags and args.from_scan is None:
                raise ValueError("supply lesson tags or a scan report")
            path = ROOT / "rsi/knowledge.json"
            knowledge = load(path)
            if args.archived:
                if args.from_scan is not None:
                    raise ValueError("archived retrieval uses explicit lesson tags")
                result = retrieve_archived(path, knowledge, args.tags, args.limit, statuses=args.status,
                                           lesson_bytes=args.lesson_bytes, revision_limit=args.history_limit)
            elif args.from_scan is not None:
                result = retrieve_from_scan(knowledge, load(args.from_scan), args.tags, args.limit,
                                            statuses=args.status, per_trace=args.per_trace, lesson_bytes=args.lesson_bytes)
            else:
                result = retrieve(knowledge, args.tags, args.limit, statuses=args.status, lesson_bytes=args.lesson_bytes)
        elif args.command == "record":
            result = record(args.state, args.id, args.report)
        elif args.command == "audit":
            result = audit(load_state(args.state), verify=args.verify)
        elif args.command == "archive":
            path = args.state if args.kind == "decision" else ROOT / "rsi/knowledge.json"
            result = archive(path, args.kind, args.keys)
        elif args.command == "lookup":
            path = args.state if args.kind == "decision" else ROOT / "rsi/knowledge.json"
            result = lookup(path, args.kind, args.id, args.history_limit)
        else:
            result = net_value(load(args.document))
    except (OSError, KeyError, TypeError, ValueError, AttributeError, ImportError,
            subprocess.SubprocessError, *database_errors) as error:
        print(f"frugal-rsi: invalid or unavailable input ({type(error).__name__})", file=sys.stderr)
        return 2
    print(as_json(result, compact=getattr(args, "compact", False)))
    return 1 if args.command == "audit" and not result["pass_"] else 0


if __name__ == "__main__":
    sys.exit(main())
