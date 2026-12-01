"""Attribute static Vercel scheduling declarations without running a build."""

from collections import defaultdict
import re
from pathlib import PurePosixPath


SEGMENT = re.compile(r"[A-Za-z0-9_~-][A-Za-z0-9_.~-]*")
GROUP = re.compile(r"\([A-Za-z0-9_-]+\)")
NEXT_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx"}
FUNCTION_EXTENSIONS = {".js", ".mjs", ".cjs", ".ts"}
SCHEDULE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,255}")
QUEUE_TOPIC = re.compile(r"[A-Za-z0-9_-]+")


def has_expression(item):
    if not isinstance(item, dict):
        return False
    expression = item.get("schedule")
    return isinstance(expression, str) and 1 <= len(expression) <= 256 and bool(expression.strip())


def cron_path(item):
    if not has_expression(item):
        return None
    target = item.get("path")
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


def routes_by_project(root, projects, project_roots, custom_routing, entrypoints):
    routes = defaultdict(list)
    routers = {project: {folder for folder in ("app", "pages") if (project / folder).is_dir()}
               for project in projects if project not in custom_routing}
    for entry in entrypoints:
        path = root / entry.removeprefix("entry:")
        project = next((parent for parent in path.parents if parent in project_roots), None)
        if project not in routers:
            continue
        route = next_route(path, project, routers[project])
        if route is not None:
            routes[project, route].append(entry)
    return routes


def attribute_legacy(jobs, routes):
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


def private_functions(root, project, project_roots, functions, sources):
    identifiers = defaultdict(list)
    if not isinstance(functions, dict) or len(functions) > 256:
        return identifiers
    for filename, settings in functions.items():
        if not isinstance(settings, dict) or settings.get("experimentalTriggers") != [{"type": "schedule/v1beta"}]:
            continue
        parts = filename.split("/")
        path = PurePosixPath(filename)
        if len(parts) < 2 or parts[0] != "api" or path.suffix not in FUNCTION_EXTENSIONS or any(
                not SEGMENT.fullmatch(part) for part in parts) or filename.endswith(".d.ts"):
            continue
        absolute = project / filename
        source = absolute.relative_to(root).as_posix()
        owner = next((parent for parent in absolute.parents if parent in project_roots), None)
        if owner == project and source in sources:
            identifiers[path.with_suffix("").as_posix()].append(source)
    return identifiers


def schedule_target(name, item):
    if not SCHEDULE_NAME.fullmatch(name) or not has_expression(item):
        return None
    targets = {"path", "function", "topic"} & item.keys()
    if len(targets) != 1:
        return None
    target, = targets
    if ("service" in item and target != "function") or ("requestMethod" in item and target != "path"):
        return None
    return target


def attribute_beta(root, jobs, routes, project_roots, sources, *, complete):
    summaries, edges, private = [], set(), set()
    for project, (name, declared, entries, functions) in sorted(jobs.items(), key=lambda item: item[1][0]):
        local_functions = private_functions(root, project, project_roots, functions, sources) if complete else {}
        linked = queues = 0
        for label, item in entries:
            target = schedule_target(label, item)
            candidates = ()
            if target == "path" and item.get("requestMethod", "POST") in ("GET", "POST"):
                candidates = routes.get((project, cron_path(item)), ())
            elif target == "function" and "service" not in item and isinstance(item["function"], str):
                possible = local_functions.get(item["function"], ())
                if len(possible) == 1:
                    private.add(possible[0])
                    candidates = ("entry:" + possible[0],)
            elif target == "topic" and isinstance(item["topic"], str) and QUEUE_TOPIC.fullmatch(item["topic"]):
                queues += 1
            if len(candidates) == 1:
                linked += 1
                edges.add(("schedule-beta:" + name, candidates[0], "possible-target"))
        summaries.append(dict(config=name, declared=declared, linked=linked, queues=queues,
                              unresolved=declared - linked - queues))
    return summaries, edges, private
