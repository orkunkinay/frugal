"""Trace possible cost dependencies through the static inventory graph."""

from collections import defaultdict, deque


def trace(report, entrypoint, *, max_depth=8, max_files=80):
    if type(max_depth) is not int or not 0 <= max_depth <= 20:
        raise ValueError("trace depth must be 0–20")
    if type(max_files) is not int or not 1 <= max_files <= 200:
        raise ValueError("trace file limit must be 1–200")
    graph = report["graph"]
    start = "entry:" + entrypoint
    if not any(node["id"] == start and node["kind"] == "entrypoint" for node in graph["nodes"]):
        raise ValueError("unknown entrypoint in static inventory")

    imports = defaultdict(set)
    meters = defaultdict(set)
    hosts = set()
    for edge in graph["edges"]:
        source, target, relation = edge["source"], edge["target"], edge["relationship"]
        if relation == "imports":
            imports[source.removeprefix("file:")].add(target.removeprefix("file:"))
        elif relation == "possible-meter":
            meters[source.removeprefix("service:")].add(target.rsplit("/", 1)[-1])
        elif relation == "possible-host" and source == start:
            hosts.add(target.removeprefix("service:"))

    paths = {entrypoint: [entrypoint]}
    pending = deque([entrypoint])
    limited = report["truncated"] or report["scope"] != "repository"
    while pending:
        path = pending.popleft()
        for imported in sorted(imports[path]):
            if imported in paths:
                continue
            if len(paths[path]) > max_depth or len(paths) >= max_files:
                limited = True
                continue
            paths[imported] = [*paths[path], imported]
            pending.append(imported)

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
    return dict(version=1, scope="static-imports", entrypoint=entrypoint, files=len(paths),
                truncated=limited, skipped=report["skipped"], services=services,
                findings=findings, omitted_findings=omitted_findings)
