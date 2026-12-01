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
        for imported in sorted(links[path]):
            if imported in paths:
                continue
            if len(paths[path]) > max_depth or len(paths) >= max_files:
                limited = True
                continue
            paths[imported] = [*paths[path], imported]
            pending.append(imported)
    return paths, limited


def trace(report, entrypoint, *, max_depth=8, max_files=80):
    graph = report["graph"]
    start = "entry:" + entrypoint
    if not any(node["id"] == start and node["kind"] == "entrypoint" for node in graph["nodes"]):
        raise ValueError("unknown entrypoint in static inventory")

    imports = defaultdict(set)
    meters = defaultdict(set)
    hosts = set()
    schedules = []
    beta_schedules = []
    for edge in graph["edges"]:
        source, target, relation = edge["source"], edge["target"], edge["relationship"]
        if relation == "imports":
            imports[source.removeprefix("file:")].add(target.removeprefix("file:"))
        elif relation == "possible-meter":
            meters[source.removeprefix("service:")].add(target.rsplit("/", 1)[-1])
        elif relation == "possible-host" and source == start:
            hosts.add(target.removeprefix("service:"))
        elif relation == "possible-target" and target == start and source.startswith("schedule:"):
            schedules.append(source.removeprefix("schedule:"))
        elif relation == "possible-target" and target == start and source.startswith("schedule-beta:"):
            beta_schedules.append(source.removeprefix("schedule-beta:"))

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
    for host in sorted(hosts):
        services.setdefault(host, dict(via=[entrypoint], kind="possible-host", line=None, meters=sorted(meters[host])))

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
    if schedules:
        result["scheduled_by"] = sorted(schedules)
    if beta_schedules:
        result["vercel_scheduled_by"] = sorted(beta_schedules)
    return result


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
