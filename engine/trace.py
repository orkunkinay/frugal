"""Trace possible cost dependencies through the static inventory graph."""

from collections import defaultdict, deque
from pathlib import Path

from .discovery import is_candidate, wider_review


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

    def describe(entrypoint):
        start = "entry:" + entrypoint
        paths, limited = bounded_paths(imports, (entrypoint,), max_depth, max_files)
        limited = limited or report["truncated"] or report["scope"] != "repository"
        services = {}
        for provider, evidence in report["providers"].items():
            reachable = [item for item in evidence if item["path"] in paths]
            if reachable:
                closest = min(reachable, key=lambda item: (len(paths[item["path"]]), item["path"],
                                                           item["line"], item["kind"]))
                services[provider] = dict(via=paths[closest["path"]], kind=closest["kind"],
                                          line=closest["line"], meters=sorted(meters[provider]))
        for host in sorted(hosts[start]):
            services.setdefault(host, dict(via=[entrypoint], kind="possible-host", line=None,
                                           meters=sorted(meters[host])))
        findings = []
        omitted_findings = 0
        for item in report["findings"]:
            if item["path"] not in paths:
                continue
            if len(findings) == 10:
                omitted_findings += 1
                continue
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

    return {entrypoint: describe(entrypoint) for entrypoint in entrypoints}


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
