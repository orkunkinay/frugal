"""Trace possible cost dependencies through the static inventory graph."""

from collections import defaultdict, deque
from pathlib import Path

from .discovery import is_candidate, wider_review

FINDING_LIMIT = 10
MIN_SHARED_EVIDENCE_ROWS = 64


def bounded_paths(links, origins, max_depth, max_files):
    if type(max_depth) is not int or not 0 <= max_depth <= 20:
        raise ValueError("trace depth must be 0–20")
    if type(max_files) is not int or not 1 <= max_files <= 200:
        raise ValueError("trace file limit must be 1–200")
    ordered = sorted(origins)
    paths = {path: [path] for path in ordered[:max_files]}
    pending = deque(paths)
    limited = len(ordered) > max_files
    while pending:
        path = pending.popleft()
        for imported in sorted(links.get(path, ())):
            if imported in paths:
                continue
            if len(paths[path]) > max_depth or len(paths) >= max_files:
                limited = True
                continue
            paths[imported] = [*paths[path], imported]
            pending.append(imported)
    return paths, limited


def validate_entrypoints(entrypoints):
    if (not isinstance(entrypoints, (tuple, list)) or not 1 <= len(entrypoints) <= 16
            or any(not isinstance(path, str) for path in entrypoints)
            or len(set(entrypoints)) != len(entrypoints)):
        raise ValueError("choose 1–16 distinct entrypoints")


def trace(report, entrypoint, *, max_depth=8, max_files=80):
    return trace_many(report, (entrypoint,), max_depth=max_depth, max_files=max_files)[entrypoint]


def index_evidence(report, reachable):
    """Keep the best provider row and first ranked findings per reachable path."""
    provider_index = {}
    for provider, rows in report["providers"].items():
        provider_index[provider] = best = {}
        for row in rows:
            path = row["path"]
            if path not in reachable:
                continue
            prior = best.get(path)
            if prior is None or (row["line"], row["kind"]) < (prior["line"], prior["kind"]):
                best[path] = row

    findings = defaultdict(list)
    counts = defaultdict(int)
    for order, row in enumerate(report["findings"]):
        path = row["path"]
        if path in reachable:
            if counts[path] < FINDING_LIMIT:
                findings[path].append((order, row))
            counts[path] += 1
    return provider_index, findings, counts


def trace_many(report, entrypoints, *, max_depth=8, max_files=80):
    """Trace individual entrypoints using one static graph and a shared edge index."""
    validate_entrypoints(entrypoints)
    graph = report["graph"]
    starts = {"entry:" + entrypoint for entrypoint in entrypoints}
    if not starts <= {node["id"] for node in graph["nodes"] if node["kind"] == "entrypoint"}:
        raise ValueError("unknown entrypoint in static inventory")

    imports = defaultdict(set)
    meters = defaultdict(set)
    hosts = defaultdict(set)
    schedules = defaultdict(list)
    beta_schedules = defaultdict(list)
    for edge in graph["edges"]:
        source, target, relation = edge["source"], edge["target"], edge["relationship"]
        if relation == "imports":
            imports[source.removeprefix("file:")].add(target.removeprefix("file:"))
        elif relation == "possible-meter":
            meters[source.removeprefix("service:")].add(target.rsplit("/", 1)[-1])
        elif relation == "possible-host" and source in starts:
            hosts[source].add(target.removeprefix("service:"))
        elif relation == "possible-target" and target in starts:
            prefix, _, config = source.partition(":")
            if prefix == "schedule":
                schedules[target].append(config)
            elif prefix == "schedule-beta":
                beta_schedules[target].append(config)

    evidence = None

    def describe(entrypoint, paths, limited):
        start = "entry:" + entrypoint
        limited = limited or report["truncated"] or report["scope"] != "repository"
        services = {}
        sources = evidence[0] if evidence else report["providers"]
        for provider, rows in sources.items():
            reachable = ([rows[path] for path in paths if path in rows] if evidence else
                         [item for item in rows if item["path"] in paths])
            if reachable:
                closest = min(reachable, key=lambda item: (len(paths[item["path"]]), item["path"],
                                                          item["line"], item["kind"]))
                services[provider] = dict(via=paths[closest["path"]], kind=closest["kind"],
                                          line=closest["line"], meters=sorted(meters[provider]))
        for host in sorted(hosts[start]):
            services.setdefault(host, dict(via=[entrypoint], kind="possible-host", line=None,
                                           meters=sorted(meters[host])))
        omitted_findings = 0
        if evidence:
            from heapq import merge
            from itertools import islice

            _, by_path, counts = evidence
            ranked = merge(*(by_path[path] for path in paths if path in by_path))
            rows = [row for _, row in islice(ranked, FINDING_LIMIT)]
            omitted_findings = sum(counts.get(path, 0) for path in paths) - len(rows)
        else:
            rows = []
            for row in report["findings"]:
                if row["path"] not in paths:
                    continue
                if len(rows) == FINDING_LIMIT:
                    omitted_findings += 1
                else:
                    rows.append(row)
        findings = []
        for item in rows:
            fields = {key: item[key] for key in ("rule", "line", "confidence", "impact", "evidence")}
            findings.append(dict(fields, via=paths[item["path"]]))
        result = dict(version=1, scope="static-imports", entrypoint=entrypoint, files=len(paths),
                      truncated=limited, skipped=report["skipped"], services=services,
                      findings=findings, omitted_findings=omitted_findings)
        if schedules[start]:
            result["scheduled_by"] = sorted(schedules[start])
        if beta_schedules[start]:
            result["vercel_scheduled_by"] = sorted(beta_schedules[start])
        return result

    # Small inventories cost less to filter directly than to prepare and merge.
    if (len(entrypoints) == 1 or len(report["findings"]) + sum(map(len, report["providers"].values()))
            < MIN_SHARED_EVIDENCE_ROWS):
        return {entrypoint: describe(entrypoint, *bounded_paths(imports, (entrypoint,), max_depth, max_files))
                for entrypoint in entrypoints}

    walks = {entrypoint: bounded_paths(imports, (entrypoint,), max_depth, max_files)
             for entrypoint in entrypoints}
    reachable = {path for paths, _ in walks.values() for path in paths}
    evidence = index_evidence(report, reachable)
    return {entrypoint: describe(entrypoint, *walk) for entrypoint, walk in walks.items()}


def impact(report, *, max_depth=8, max_files=160):
    changes = report["changed_paths"]
    if changes is None:
        raise ValueError("entrypoint impact requires a Git comparison")
    graph = report["graph"]
    files = {node["id"].removeprefix("file:") for node in graph["nodes"] if node["kind"] == "file"}
    sources = {path for path in changes if is_candidate(Path(path))}
    reverse = defaultdict(set)
    for edge in graph["edges"]:
        if edge["relationship"] == "imports":
            reverse[edge["target"].removeprefix("file:")].add(edge["source"].removeprefix("file:"))
    paths, limited = bounded_paths(reverse, sources & files, max_depth, max_files)
    entries = {node["id"].removeprefix("entry:") for node in graph["nodes"] if node["kind"] == "entrypoint"}
    reached = sorted(entries & paths.keys(), key=lambda path: (len(paths[path]), path))
    entrypoints = [dict(path=path, relationship="direct" if len(paths[path]) == 1 else "import",
                        via=list(reversed(paths[path]))) for path in reached[:20]]
    return dict(version=1, scope="static-diff-impact", entrypoints=entrypoints, visited_files=len(paths),
                unmapped_sources=len(sources - files), skipped=report["skipped"],
                omitted_entrypoints=max(0, len(reached) - len(entrypoints)), review_reasons=wider_review(changes),
                truncated=limited or report["truncated"] or report["scope"] != "repository")
