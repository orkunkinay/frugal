"""Attribute legacy Vercel cron paths to possible local Next.js handlers."""

from collections import defaultdict
import re


SEGMENT = re.compile(r"[A-Za-z0-9_~-][A-Za-z0-9_.~-]*")
GROUP = re.compile(r"\([A-Za-z0-9_-]+\)")
NEXT_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx"}


def cron_path(item):
    if not isinstance(item, dict):
        return None
    target, expression = item.get("path"), item.get("schedule")
    if not isinstance(expression, str) or not 1 <= len(expression) <= 256 or not expression.strip():
        return None
    if not isinstance(target, str) or not target.startswith("/") or len(target) > 512:
        return None
    if target == "/" or all(SEGMENT.fullmatch(part) for part in target[1:].split("/")):
        return target
    return None


def next_route(path, project, primary_routers):
    if path.suffix not in NEXT_EXTENSIONS or path.name.endswith(".d.ts"):
        return None
    parts = path.relative_to(project).parts
    in_src = parts[0] == "src"
    if in_src:
        parts = parts[1:]
    router = parts[0]
    if in_src and router in primary_routers:
        return None
    if router == "app" and path.stem == "route" and path.suffix in {".js", ".ts"}:
        segments = [part for part in parts[1:-1] if not GROUP.fullmatch(part)]
        if any(part.startswith("_") for part in segments):
            return None
    elif parts[:2] == ("pages", "api") and len(parts) > 2:
        segments = list(parts[1:-1])
        if path.stem != "index":
            segments.append(path.stem)
    else:
        return None
    return "/" + "/".join(segments) if all(SEGMENT.fullmatch(part) for part in segments) else None


def attribute(root, jobs, project_roots, custom_routing, entrypoints, *, complete):
    routes = defaultdict(list)
    if complete:
        routers = {project: {folder for folder in ("app", "pages") if (project / folder).is_dir()}
                   for project in jobs}
        for entry in entrypoints:
            path = root / entry.removeprefix("entry:")
            project = next((parent for parent in path.parents if parent in project_roots), None)
            if project not in jobs or project in custom_routing:
                continue
            route = next_route(path, project, routers[project])
            if route is not None:
                routes[project, route].append(entry)
    summaries, edges = [], set()
    for project, (name, declared, entries) in sorted(jobs.items(), key=lambda item: item[1][0]):
        linked = 0
        for item in entries:
            candidates = routes.get((project, cron_path(item)), ())
            if len(candidates) == 1:
                linked += 1
                edges.add(("schedule:" + name, candidates[0], "possible-target"))
        summaries.append(dict(config=name, declared=declared, linked=linked, unresolved=declared - linked))
    return summaries, edges
