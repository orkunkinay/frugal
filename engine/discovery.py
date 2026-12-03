"""Bounded, static, evidence-only repository inventory and lint."""

import ast
from bisect import bisect_right
from collections import Counter, defaultdict
from functools import lru_cache
from itertools import chain, islice
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile

from .providers import (
    CLOUDFLARE_D1, CLOUDFLARE_DURABLE_OBJECTS, CLOUDFLARE_KV, CLOUDFLARE_OBSERVABILITY, CLOUDFLARE_QUEUES, CLOUDFLARE_R2,
    PROVIDERS, WRANGLER_CONFIGS, provider_for,
)

WRANGLER_PRODUCTS = {"observability": (CLOUDFLARE_OBSERVABILITY, "observability-settings"),
                     "queues": (CLOUDFLARE_QUEUES, "queue-declaration"),
                     "kv": (CLOUDFLARE_KV, "kv-binding"),
                     "d1": (CLOUDFLARE_D1, "d1-binding"),
                     "durable_objects": (CLOUDFLARE_DURABLE_OBJECTS, "durable-object-binding"),
                     "durable_exports": (CLOUDFLARE_DURABLE_OBJECTS, "durable-object-export")}

CODE = {".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".py"}
JS_CODE = CODE - {".py"}
# Omit hidden directories, generated content, and common dependency trees.
SKIP = {"node_modules", "vendor", "dist", "build", "coverage", "venv", "var", "__pycache__"}
MAX_BYTES = 256 * 1024
MAX_FILES = 4000
MAX_ENTRIES = 40_000
MAX_DIRECTORIES = 2000
MAX_SCAN_BYTES = 64 * 1024 * 1024
MAX_SIGNALS_PER_FILE = 256
MAX_ALIAS_PREFIXES = 32

# Rule text is fixed. Reports never contain snippets or literal values from source.
RULES = {
    "network-timer": ("high", "high", "low", "A recurring timer directly wraps a network request.",
                      "active clients × active seconds / interval × requests",
                      "Pause on hidden tabs, deduplicate, or use change events.",
                      "Pausing increases staleness. Push adds connections and reconnect work.",
                      "Record requests per visible and hidden session over a fixed duration."),
    "background-query-polling": ("medium", "high", "low",
                                 "A TanStack React query explicitly enables recurring background refresh.",
                                 "active query keys across clients × hidden seconds / interval × delivered fetch fraction",
                                 "Count physical fetches during hidden sessions. Review whether background updates are required.",
                                 "Pausing refresh can delay time-sensitive data. Verify the first result after returning to the page.",
                                 "Replay known visibility changes and count actual query function calls with matching freshness."),
    "loop-query": ("medium", "high", "medium", "A loop body contains a query or outbound request.",
                   "requests × items × calls per item",
                   "Batch lookups, bound per-item work, or use a joined query.",
                   "Batching changes failure granularity. Joins can increase returned rows.",
                   "Run the same request with 1, 10, and 100 items and count downstream calls."),
    "eager-async-gather": ("medium", "medium", "medium",
                          "An asyncio.gather call expands a comprehension of calls over a runtime collection.",
                          "selected items × pending task overhead",
                          "Measure pending tasks and consider a fixed worker pool for large collections.",
                          "An active concurrency limit can coexist with many pending tasks. Preserve ordering, error and cancellation behavior.",
                          "Replay the same jobs with equal active concurrency and compare live tasks, peak allocations and outputs."),
    "wildcard-select": ("medium", "medium", "low", "A query projects every column.",
                        "queries × rows × serialized bytes per row",
                        "Select fields required by the consumer and paginate when needed.",
                        "A narrower projection needs an explicit consumer contract.",
                        "Compare serialized response size and output equivalence under the same dataset."),
    "embedded-wildcard-select": ("medium", "medium", "low", "A Supabase selector requests every column of an embedded relation.",
                                 "queries × parent rows × related rows per parent × serialized bytes per related row",
                                 "Select the related fields needed by consumers and review child result limits.",
                                 "A narrower response or smaller child result requires a consumer contract.",
                                 "Compare parent and child counts, response bytes, and required output at the same access scope."),
    "exact-row-count": ("medium", "medium", "medium", "A Supabase read requests an exact row count.",
                        "count requests × rows examined per exact count",
                        "Profile filters and indexes. Consider approximate or cached counts when consumers permit them.",
                        "Stale estimates can change pagination, totals, and user decisions.",
                        "Compare exact results and rows visited on representative plans before changing count semantics."),
    "dynamic-page": ("medium", "high", "medium", "A page awaits searchParams or explicitly forces dynamic rendering.",
                     "page requests × origin fraction × bytes and active CPU",
                     "Separate public stable data from request-specific rendering and check cache eligibility.",
                     "Static variants introduce regeneration and possible staleness. Preserve authentication and SEO.",
                     "Compare cache status, pairwise output correctness, origin bytes, and function invocations."),
    "static-build-fetch": ("medium", "medium", "medium", "A static route parameter generator explicitly calls fetch with an HTTP URL.",
                           "builds × parent parameter sets × uncached downstream calls and response bytes",
                           "Measure per-group reads and compare a complete route publication when the same public scope and freshness permit.",
                           "Fewer requests can carry more bytes. Incomplete publication can omit required pages.",
                           "Compare local build call and body counters and verify every independently expected exported route."),
    "cache-bypass": ("medium", "medium", "medium", "A fetch specifies no-store.",
                     "fetches × uncached fraction × downstream bytes and execution",
                     "Investigate a bounded cache only where keying and staleness are safe.",
                     "Never share authenticated data across users. TTL changes freshness.",
                     "Replay repeated equivalent requests and inspect downstream counters."),
    "provider-call": ("medium", "high", "medium", "A metered model API method is called.",
                      "calls × input and output tokens, plus tool and retry usage",
                      "Set output and step budgets, deduplicate, and evaluate a smaller model.",
                      "A smaller model can change completion quality and fallback rates.",
                      "Record token counters and quality on a representative task set."),
    "nested-model-retry": ("high", "high", "medium",
                           "An identified Python model SDK call can retry inside an explicit application retry loop.",
                           "operations × application attempts × (1 + SDK retries) × work per attempt",
                           "Check the installed SDK and coordinate attempt limits, timeouts, and provider retry signals.",
                           "Reducing retries can lose successful recovery. Failed attempts may have unresolved usage.",
                           "Count transport attempts and successful responses under sustained failures and late recovery."),
    "unbounded-loop": ("medium", "high", "medium", "A syntactically infinite loop contains an outbound call.",
                       "attempts × per-attempt resource consumption",
                       "Verify exits and cap attempts and elapsed time. Use bounded retries with jitter.",
                       "A bounded retry can surface a transient failure. Preserve idempotency.",
                       "Use a local stub that keeps failing and count attempts before termination."),
    "broad-middleware": ("low", "medium", "low", "An application middleware or proxy file is present.",
                         "matched requests × middleware work",
                         "Check the matcher and skip static or irrelevant paths if safe.",
                         "Narrowing scope can bypass required authentication or routing.",
                         "Compare middleware matches, CPU, and authorization for representative route classes."),
    "durable-object-external-gate": ("medium", "medium", "medium", "A Durable Object request waits on a fetch while holding its event gate.",
                                    "blocked events per object × external wait duration",
                                    "Check whether authorized, state-independent work can be served before the object hop.",
                                    "Keep state-dependent work ordered and preserve authorization, cache behavior, and freshness.",
                                    "Replay independent and state-dependent requests during a held operation and compare responses and object calls."),
    "image-transform": ("medium", "medium", "medium", "A route calls an image transformation or image proxy helper.",
                        "transform requests × miss fraction; key cardinality drives reuse",
                        "Normalize transform variants, precompute stable assets, or cache responses safely.",
                        "Precomputation adds build and storage costs. Restrict variants within quality requirements.",
                        "Count distinct output variants, cache misses, and transformed bytes."),
    "loop-logging": ("medium", "medium", "low", "A loop logs per item.",
                     "executions × items × emitted bytes",
                     "Aggregate routine logs and preserve security or diagnostic events.",
                     "Sampling removes individual observations during incident analysis.",
                     "Measure log bytes before and after a representative batch."),
}

# JavaScript signals use bounded lexical windows. Python uses AST below.
LEX = re.compile(r"""//[^\n]*|/\*[\s\S]*?\*/|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`""")
NETWORK = r"\b(?:fetch|axios\.(?:get|post)|\w+\.query)\s*\("
QUERY = r"\b\w+\.(?:query|findMany|findUnique|select|execute|rpc)\s*\("
JS_ITERATION = re.compile(r"(?P<loop>\bfor\b\s*(?:await\b\s*)?)\(|\.(?:map|forEach)\s*\(")
JS_TIMER = re.compile(r"(?<![\w$])setInterval\s*\(")
JS_INLINE_CALLBACK = re.compile(
    r"\s*(?:async\b\s*)?(?:(?P<function>function(?:\s+[\w$]+)?\s*)?(?P<params>\()|[A-Za-z_$][\w$]*\s*=>)"
)
JS_UNBRACED_PREFIX = re.compile(r"(?:(?:await|void)\b\s*){0,2}")
JS_LOCAL_BINDING = re.compile(r"(?<![\w$])(?:const|let)\s+(?P<name>[A-Za-z_$][\w$]*)\s*=\s*")
JS_EVAL = re.compile(r"\beval\b")
JS_SPACE = re.compile(r"\s*")
JS_BORDER = re.compile(r"[()\[\]{},;]")
JS_OPENER = {"(": ")", "[": "]", "{": "}"}
JS_LOOP_CALL = re.compile(NETWORK + "|" + QUERY)
JS_NETWORK_CALL = re.compile(NETWORK)
JS_DEFAULT_NETWORK = re.compile(r"\s*[A-Za-z_$][\w$]*\s*=\s*" + NETWORK)
JS_WILDCARD_SELECT = re.compile(r"\.select\s*\(\s*['\"]\*['\"]")
# At least one listed literal is necessary for each matcher to succeed.
JS_PATTERNS = {
    "wildcard-select": ((".select",), JS_WILDCARD_SELECT),
    "dynamic-page": (("searchParams", "force-dynamic"),
                     re.compile(r"\bawait\s+(?:props\.)?searchParams\b|\bdynamic\s*=\s*['\"]force-dynamic['\"]")),
    "cache-bypass": (("no-store",), re.compile(r"\bfetch\s*\([^;]{0,260}?\bcache\s*:\s*['\"]no-store['\"]")),
    "provider-call": ((".create",), re.compile(r"\.(?:chat\.completions|responses|messages)\.create\s*\(")),
    "unbounded-loop": (("while",), re.compile(r"\bwhile\s*\(\s*true\s*\)\s*\{[^}]{0,340}?" + NETWORK)),
    "image-transform": (("sharp", "transformImage", "proxyImage"),
                        re.compile(r"\b(?:sharp|transformImage|proxyImage)\s*\(")),
    "loop-logging": (("for",),
                     re.compile(r"\bfor\s*\([^\n]{1,200}\)\s*\{[^}]{0,320}?\bconsole\.(?:log|info|debug)\s*\(")),
}
# Masking erases source text with spaces, so it cannot create these literals.
JS_SOURCE_MARKERS = tuple(dict.fromkeys((
    "import", "from", "require", "process.env.", "for", ".map", "setInterval", "generateStaticParams",
    *(marker for markers, _ in JS_PATTERNS.values() for marker in markers),
)))
JS_NAME = r"[A-Za-z_$][\w$]{0,63}"
JS_IDENTIFIER = re.compile(JS_NAME)
SUPABASE_FACTORIES = {"@supabase/supabase-js": {"createClient"}, "@supabase/ssr": {"createBrowserClient", "createServerClient"}}
SUPABASE_IMPORT = re.compile(r"\bimport\s*\{(?P<names>[^}]{1,512})\}\s*from\s*"
                             r"(?P<quote>['\"])(?P<package>@supabase/(?:supabase-js|ssr))(?P=quote)")
JS_IMPORT_NAME = re.compile(fr"({JS_NAME})(?:\s+as\s+({JS_NAME}))?")
NEXT_IMAGE_IMPORT = re.compile(
    fr"(?<![\w$.])import\s+(?!type\b)(?:(?P<default>{JS_NAME})(?:\s*,\s*\{{[^{{}}]{{1,256}}\}})?"
    r"|\{(?P<named>[^{}]{1,256})\})\s+from\s*(?P<quote>['\"])next/image(?P=quote)"
)
R2_CLIENT_IMPORT = re.compile(r"\bimport\s*\{(?P<names>[^{}]{1,512})\}\s*from\s*"
                              r"(?P<quote>['\"])@aws-sdk/client-s3(?P=quote)")
R2_CLIENT = re.compile(fr"(?<![\w$.])const\s+{JS_NAME}\s*=\s*new\s+(?P<factory>{JS_NAME})\s*\(\s*\{{")
R2_PROPERTY = re.compile(fr"(?:(?P<bare>{JS_NAME})|(?P<quote>['\"])(?P<quoted>{JS_NAME})(?P=quote))"
                          r"\s*:\s*(?P<value>[\s\S]+)")
R2_MARKER = ".r2.cloudflarestorage.com"
R2_HOST_TAIL = re.compile(fr"(?:\.(?:eu|fedramp|us))?{re.escape(R2_MARKER)}/?", re.IGNORECASE)
R2_URL = re.compile(fr"https://(?:(?P<template>\$\{{\s*{JS_NAME}(?:\.{JS_NAME}){{0,4}}\s*}})|[0-9a-f]{{32}})"
                    + R2_HOST_TAIL.pattern, re.IGNORECASE)
JS_FACTORY_BINDING = re.compile(fr"(?<![\w$.])const\s+(?P<receiver>{JS_NAME})\s*=\s*(?P<factory>{JS_NAME})"
                                r"\s*(?:<[\w.$]{1,80}>\s*)?\(")
JS_SCOPE_TOKEN = re.compile(r"[(){}\[\]]")
JS_MEMBER_CALL = re.compile(fr"\s*(?P<dot>\.)\s*(?P<method>{JS_NAME})\s*\(")
JS_MEMBER_ACCESS = re.compile(r"\s*\.")
JS_EMPTY_SELECT = re.compile(r"\.\s*select\s*\(\s*\)")
SUPABASE_MUTATIONS = {"insert", "update", "upsert", "delete"}
SUPABASE_MUTATION_FILTERS = {"eq", "neq", "gt", "gte", "lt", "lte", "is", "in", "match", "filter", "like", "ilike"}
POSTGREST_NAME = r'(?:[A-Za-z_][\w$]*|"(?:[^"]|"")+")'
POSTGREST_EMBED = re.compile(fr"(?:\.\.\.)?(?:{POSTGREST_NAME}\s*:\s*)?(?P<relation>{POSTGREST_NAME})"
                            fr"(?:\s*!\s*{POSTGREST_NAME}){{0,2}}")
POSTGREST_BOUNDARY = re.compile(r'"(?:[^"]|"")*"|[(),*"]')
POSTGREST_AGGREGATES = {"avg", "count", "max", "min", "sum"}
IMPORT = re.compile(
    r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\(\s*)['"](#[@A-Za-z0-9_./-]{1,159}|[@A-Za-z0-9_./-]{1,160})['"]"""
)
ROUTE = re.compile(r"(?:^|/)(?:app/(?:.*/)?route|pages/api/.+|workers/[^/]+|functions/.+)\.[^.]+$")
PAGE = re.compile(r"(?:^|/)app/(?:.*/)?page\.[^.]+$")
DEPENDENCY_FILES = {"package.json", "package-lock.json", "npm-shrinkwrap.json", "yarn.lock", "pnpm-lock.yaml",
                    "bun.lock", "bun.lockb", "pyproject.toml", "Pipfile", "Pipfile.lock", "poetry.lock", "uv.lock",
                    "go.mod", "go.sum", "Cargo.toml", "Cargo.lock", "Gemfile", "Gemfile.lock"}
ROUTING_FILES = {"tsconfig.json", "jsconfig.json", "next.config.js", "next.config.cjs",
                 "next.config.mjs", "next.config.ts", "_redirects", "_headers"}
NEXT_ROUTING = re.compile(r"\b(?:rewrites|redirects|basePath|pageExtensions)\b")
DEPLOYMENT_FILES = {"Dockerfile", "Containerfile", "Procfile", "compose.yaml", "compose.yml",
                    "docker-compose.yaml", "docker-compose.yml", "fly.toml", "netlify.toml", "render.yaml"}
PROVIDER_CONFIGS = tuple(config for provider in PROVIDERS for config in provider.configs)


def read_source(path):
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    try:
        if path.is_symlink() or not stat.S_ISREG(path.lstat().st_mode):
            return None
        with os.fdopen(os.open(path, flags), "rb") as source:
            if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
                return None
            data = source.read(MAX_BYTES + 1)
        if len(data) <= MAX_BYTES and b"\0" not in data:
            return data.decode("utf-8")
    except (OSError, UnicodeError):
        return None
    return None


CANDIDATE_NAMES = {"package.json", "tsconfig.json"} | {
    Path(name).name for provider in PROVIDERS for name in provider.configs
}


def is_candidate(path):
    return path.suffix in CODE or path.name in CANDIDATE_NAMES


def focused_candidates(root, changes):
    paths = []
    for name in islice(sorted(changes), MAX_ENTRIES):
        relative = Path(name)
        if relative.is_absolute() or any(part.startswith(".") or part in SKIP for part in relative.parts):
            continue
        path = root / relative
        if not is_candidate(path):
            continue
        if any((root / member).is_symlink() for member in (*reversed(relative.parents), relative)
               if member != Path(".")):
            continue
        if path.is_file():
            paths.append(path)
            if len(paths) >= MAX_FILES:
                return paths, True
    return paths, len(changes) > MAX_ENTRIES


def wider_review(changes):
    reasons = defaultdict(int)
    for changed in changes:
        path = Path(changed)
        name = path.name
        if name in DEPENDENCY_FILES or (name.startswith("requirements") and path.suffix == ".txt"):
            reasons["dependencies"] += 1
        elif name in ROUTING_FILES or (path.suffix in CODE and path.stem in {"middleware", "proxy"}):
            reasons["routing"] += 1
        elif (name in DEPLOYMENT_FILES or path.suffix == ".tf"
              or (changed.startswith(".github/workflows/") and path.suffix in {".yaml", ".yml"})
              or any(changed == config or changed.endswith("/" + config) for config in PROVIDER_CONFIGS)):
            reasons["deployment"] += 1
    return dict(sorted(reasons.items()))


def candidates(root):
    stack = [root]
    paths = []
    entries = 0
    directories = 0
    truncated = False
    while stack:
        directory = stack.pop()
        directories += 1
        try:
            with os.scandir(directory) as contents:
                batch = []
                for entry in contents:
                    entries += 1
                    if entries > MAX_ENTRIES:
                        return sorted(paths), True
                    if not entry.name.startswith(".") and entry.name not in SKIP:
                        batch.append(entry)
            for entry in sorted(batch, key=lambda item: item.name):
                if entry.is_dir(follow_symlinks=False):
                    stack.append(Path(entry.path))
                elif entry.is_file(follow_symlinks=False):
                    path = Path(entry.path)
                    if is_candidate(path):
                        if len(paths) >= MAX_FILES:
                            return sorted(paths), True
                        paths.append(path)
        except OSError:
            truncated = True
        if directories >= MAX_DIRECTORIES and stack:
            return sorted(paths), True
    return sorted(paths), truncated


def changed_paths(root, base):
    from .git_access import local_git_environment

    environment = local_git_environment()

    def git(*args):
        # Keep large Git inventories out of memory and never surface Git's diagnostics.
        with tempfile.TemporaryFile() as output:
            subprocess.run(["git", "-C", str(root), *args], check=True, timeout=15,
                           stdout=output, stderr=subprocess.DEVNULL, env=environment)
            output.seek(0)
            data = output.read(2 * 1024 * 1024 + 1)
            if len(data) > 2 * 1024 * 1024:
                raise ValueError("Git inventory too large")
            return data

    try:
        commit = git("rev-parse", "--verify", "--end-of-options", base + "^{commit}").strip().decode("ascii")
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError("expected a Git repository and a valid base commit") from None
    try:
        tracked = git("diff", "--relative", "--no-ext-diff", "--no-textconv", "--name-only", "-z",
                      "--no-renames", commit, "--", ".")
        untracked = git("ls-files", "--others", "--exclude-standard", "-z", "--", ".")
    except (OSError, ValueError, subprocess.SubprocessError):
        raise ValueError("could not read the Git diff locally; make the base tree available locally") from None
    return {os.fsdecode(value) for listing in (tracked, untracked) for value in listing.split(b"\0") if value}


def masked_js(source):
    literals = {'"*"', "'*'", '"no-store"', "'no-store'", '"force-dynamic"', "'force-dynamic'"}

    def mask(match):
        value = match.group()
        return value if value in literals else re.sub(r"[^\n]", " ", value)

    return LEX.sub(mask, source)


def js_boundary(code, start, limit, stops):
    stack = []
    for match in JS_BORDER.finditer(code, start, limit):
        token = match[0]
        if not stack and token in stops:
            return match.start()
        if token in JS_OPENER:
            stack.append(JS_OPENER[token])
        elif token in ")]}" and (not stack or stack.pop() != token):
            return None
    return limit


def js_unused_arrows(code, source, start, end):
    """Yield local arrow spans when the complete block shows no reference."""
    if source.find(r"\u", start, end) != -1 or JS_EVAL.search(code, start, end):
        return
    for binding in JS_LOCAL_BINDING.finditer(code, start, end):
        callback = JS_INLINE_CALLBACK.match(code, binding.end(), end)
        if callback is None or callback["function"] is not None:
            continue
        body = callback.end()
        if callback["params"] is not None:
            closing = js_boundary(code, body, end, ")")
            if closing is None or closing == end:
                continue
            arrow = JS_SPACE.match(code, closing + 1, end).end()
            if not code.startswith("=>", arrow, end):
                continue
            body = arrow + 2
        body = JS_SPACE.match(code, body, end).end()
        if body == end:
            continue
        if code[body] == "{":
            stop = js_boundary(code, body + 1, end, "}")
            if stop is None or stop == end:
                continue
            stop += 1
        else:
            stop = js_boundary(code, body, end, ",;")
            if stop is None or any(ending in source[body:stop] for ending in ("\n", "\r", "\u2028", "\u2029")):
                continue
        name = re.compile(r"(?<![\w$])" + re.escape(binding["name"]) + r"(?![\w$])")
        # Read the original window for references hidden by template masking.
        if not (name.search(source, start, binding.start("name"))
                or name.search(source, binding.end("name"), end)):
            yield binding.start(), stop


def js_callback_body(code, start, limit):
    callback = JS_INLINE_CALLBACK.match(code, start, limit)
    if callback is None:
        return None, None
    start = callback.end()
    parameters = None
    if callback["params"] is not None:
        end = js_boundary(code, start, limit, ")")
        if end is None or end == limit:
            return None, None
        parameters = (start, end)
        start = JS_SPACE.match(code, end + 1, limit).end()
        if callback["function"] is None:
            if not code.startswith("=>", start, limit):
                return None, None
            start += 2
    return JS_SPACE.match(code, start, limit).end(), parameters


def js_scoped_call(code, source, start, end, pattern, complete_block):
    call = pattern.search(code, start, end)
    if call is None or not complete_block:
        return call is not None
    for left, right in js_unused_arrows(code, source, start, end):
        if call is None or call.start() < left:
            break
        if call.start() < right:
            call = pattern.search(code, right, end)
    return call is not None


def js_loop_query(code, source, marker):
    start = marker.end()
    limit = min(len(code), start + 256)
    if marker["loop"] is not None:
        end = js_boundary(code, start, limit, ")")
        if end is None or end == limit:
            return False
        start = JS_SPACE.match(code, end + 1, limit).end()
    else:
        start, _ = js_callback_body(code, start, limit)
        if start is None:
            return False
    if start == limit:
        return False
    stops = ",;)"
    if code[start] == "{":
        start += 1
        stops = "}"
    elif marker["loop"] is not None:
        # Match only an immediate call. Searching ahead would cross into later statements.
        call = JS_UNBRACED_PREFIX.match(code, start, limit).end()
        return JS_LOOP_CALL.match(code, call, limit) is not None
    # A complete body can be larger than the scan window. Inspect only its bounded prefix.
    limit = min(len(code), start + 1024)
    end = js_boundary(code, start, limit, stops)
    if end is None:
        return False
    return js_scoped_call(code, source, start, end, JS_LOOP_CALL, stops == "}" and end != limit)


def js_timer_network(code, source, marker):
    args = marker.end()
    header_limit = min(len(code), args + 256)
    start, parameters = js_callback_body(code, args, header_limit)
    if start is None or start == header_limit:
        return False
    limit = min(len(code), start + 1024)
    block = code[start] == "{"
    start += block
    end = js_boundary(code, start, limit, "}" if block else ",;)")
    if end is None or end == limit:
        return False
    delimiter = JS_SPACE.match(code, end + 1, limit).end() if block else end
    if delimiter == limit or code[delimiter] not in ",)":
        return False  # A callback invoked or transformed during setup is outside this signal.
    if js_scoped_call(code, source, start, end, JS_NETWORK_CALL, block):
        return True
    if parameters is None or JS_DEFAULT_NETWORK.match(code, *parameters) is None:
        return False
    # The first parameter uses its default only when no argument is forwarded here.
    if code[delimiter] == ")":
        return True
    delay = js_boundary(code, delimiter + 1, limit, ",)")
    if delay is None or delay == limit:
        return False
    after_delay = delay if code[delay] == ")" else JS_SPACE.match(code, delay + 1, limit).end()
    return after_delay < limit and code[after_delay] == ")"


def top_level_bindings(code, bindings):
    tokens = iter(JS_SCOPE_TOKEN.finditer(code))
    current = next(tokens, None)
    stack = []
    for binding in bindings:
        while current is not None and current.start() < binding.start():
            symbol = current[0]
            if symbol in JS_OPENER:
                stack.append(JS_OPENER[symbol])
            elif not stack or stack.pop() != symbol:
                return
            current = next(tokens, None)
        if not stack:
            yield binding


def direct_factory_initializer(code, binding):
    limit = min(len(code), binding.end() + 1024)
    close = js_boundary(code, binding.end(), limit, ")")
    if close is None or close == limit:
        return False
    following = JS_SPACE.match(code, close + 1, limit).end()
    if following == len(code) or (following < limit and code[following] in ";,"):
        return True
    if not any(char in code[close + 1:following] for char in ("\n", "\r", "\u2028", "\u2029")):
        return False
    # A following statement can begin after a line break. Operators can continue the initializer.
    word = JS_IDENTIFIER.match(code, following, limit)
    return word is not None and word[0] not in {"in", "instanceof", "as", "satisfies"}


def uncomment_js(fragment):
    return LEX.sub(lambda match: " " if match[0].startswith(("//", "/*")) else match[0], fragment)


def r2_client_endpoint(code, source, start):
    limit = min(len(code), start + 2048)
    close = js_boundary(code, start, limit, "}")
    if close is None or close == limit:
        return False
    after = JS_SPACE.match(code, close + 1, limit).end()
    if after == limit or code[after] != ")":
        return False
    endpoint = None
    while start < close:
        stop = js_boundary(code, start, close, ",")
        if stop is None:
            return False
        field = uncomment_js(source[start:stop]).strip()
        start = stop + 1
        if not field:
            continue
        prop = R2_PROPERTY.fullmatch(field)
        if prop is None:
            # Spread properties, computed keys, and methods can replace the endpoint.
            if field == "endpoint" or JS_IDENTIFIER.fullmatch(field) is None:
                return False
            continue
        if (prop["bare"] or prop["quoted"]) == "endpoint":
            if endpoint is not None:
                return False
            endpoint = prop["value"].strip()
    if not endpoint or endpoint[0] not in "'\"`" or endpoint[0] != endpoint[-1]:
        return False
    url = R2_URL.fullmatch(endpoint[1:-1])
    return url is not None and (url["template"] is None or endpoint[0] == "`")


def r2_client_bindings(code, source):
    constructors = set()
    for imported in R2_CLIENT_IMPORT.finditer(source):
        if code[imported.start()].isspace():
            continue
        start, stop = imported.span("names")
        for token in code[start:stop].split(","):
            name = JS_IMPORT_NAME.fullmatch(token.strip())
            if name and name[1] == "S3Client":
                constructors.add(name[2] or name[1])
    clients = (match for match in R2_CLIENT.finditer(code) if match["factory"] in constructors)
    return top_level_bindings(code, clients) if constructors else ()


def literal_select_options(code, source, start, close):
    comma = js_boundary(code, start, close, ",")
    if comma is None or comma == close:
        return {}
    options = uncomment_js(source[comma + 1:close]).strip()
    if not options.startswith("{") or not options.endswith("}"):
        return {}
    fields = options[1:-1].strip().removesuffix(",").split(",")
    settings = {}
    for field in fields:
        key, colon, value = (part.strip() for part in field.partition(":"))
        if not colon:
            return {}
        if key in {"head", "'head'", '"head"'} and value in {"true", "false"} and "head" not in settings:
            settings["head"] = value == "true"
        elif (key in {"count", "'count'", '"count"'} and "count" not in settings and len(value) >= 2
              and value[0] == value[-1] and value[0] in "'\"" and value[1:-1] in {"exact", "planned", "estimated"}):
            settings["count"] = value[1:-1]
        else:
            return {}
    return settings


def literal_embedded_projection(args):
    args = args.strip()
    if not args or args[0] not in "'\"`" or "*" not in args or "(" not in args or LEX.fullmatch(args) is None:
        return False
    body = args[1:-1]
    if "\\" in body or (args[0] == "`" and "${" in body):
        return False
    fields = []
    start = 0
    found = False
    for token in POSTGREST_BOUNDARY.finditer(body):
        mark = token[0]
        if mark == '"':
            return False
        if mark == "(":
            relation = POSTGREST_EMBED.fullmatch(body[start:token.start()].strip())
            embedded = relation is not None and relation["relation"].strip('"').lower() not in POSTGREST_AGGREGATES
            fields.append(embedded and (not fields or fields[-1]))
            start = token.end()
        elif mark == ")":
            if not fields:
                return False
            fields.pop()
            start = token.end()
        elif mark == ",":
            start = token.end()
        elif mark == "*" and fields and fields[-1] and not body[start:token.start()].strip():
            end = JS_SPACE.match(body, token.end()).end()
            found |= end < len(body) and body[end] in ",)"
    return found and not fields


def supabase_projection_at(code, source, end):
    limit = min(len(code), end + 1024)
    table = mutated = False
    for step in range(10):
        call = JS_MEMBER_CALL.match(code, end, limit)
        if call is None:
            return None
        close = js_boundary(code, call.end(), limit, ")")
        if close is None or close == limit:
            return None
        end = close + 1
        method = call["method"]
        if not table:
            if method == "from":
                table = True
            elif method != "schema" or step:
                return None
        elif method == "select":
            # Masking also removes actual column strings. Only remove comments here.
            args = uncomment_js(source[call.end():close])
            rules = []
            if not args.strip():
                rules.append("wildcard-select")
            elif literal_embedded_projection(args):
                rules.append("embedded-wildcard-select")
            options = {} if mutated else literal_select_options(code, source, call.end(), close)
            if options.get("count") == "exact":
                rules.append("exact-row-count")
            bodyless = call.start("dot") if options.get("head") is True else None
            return call.start("method"), rules, bodyless
        elif not mutated and method in SUPABASE_MUTATIONS:
            mutated = True
        elif not mutated or method not in SUPABASE_MUTATION_FILTERS:
            return None
    return None


def member_references(code, name, declaration):
    identifier = re.compile(r"(?<![\w$])" + re.escape(name) + r"(?![\w$])")
    refs = [ref for ref in islice(identifier.finditer(code), MAX_SIGNALS_PER_FILE + 2)
            if ref.start() != declaration]
    if len(refs) > MAX_SIGNALS_PER_FILE:
        return [], True
    # A use other than member access can be a new binding or an escaping alias.
    if any(JS_MEMBER_ACCESS.match(code, ref.end()) is None for ref in refs):
        return [], False
    direct = []
    for ref in refs:
        previous = ref.start() - 1
        while previous >= 0 and code[previous].isspace():
            previous -= 1
        if previous < 0 or code[previous] != ".":
            direct.append(ref)
    return direct, False


def supabase_client_members(code, source):
    factories = set()
    for declared in SUPABASE_IMPORT.finditer(source):
        if code[declared.start()].isspace():
            continue
        permitted = SUPABASE_FACTORIES[declared["package"]]
        start, end = declared.span("names")
        for name in code[start:end].split(","):
            imported = JS_IMPORT_NAME.fullmatch(name.strip())
            if imported and imported[1] in permitted:
                factories.add(imported[2] or imported[1])
    if not factories:
        return [], False
    created = (binding for binding in JS_FACTORY_BINDING.finditer(code) if binding["factory"] in factories)
    bindings = list(islice(top_level_bindings(code, created), 17))
    members, truncated = [], len(bindings) > 16
    for binding in bindings[:16]:
        if direct_factory_initializer(code, binding):
            refs, limited = member_references(code, binding["receiver"], binding.start("receiver"))
            members.extend(refs)
            truncated |= limited
    return members, truncated


def supabase_operations(code, source):
    project = "select" in code and (
        ("count" in source and "exact" in source) or JS_EMPTY_SELECT.search(code) is not None
        or ("head" in source and JS_WILDCARD_SELECT.search(code) is not None))
    realtime = "channel" in code and ("subscribe" in code or "httpSend" in code)
    if r"\u" in source or not (project or realtime):
        return [], set(), [], False
    members, truncated = supabase_client_members(code, source)
    projections, bodyless, transports = [], set(), []
    if project:
        for ref in members:
            projection = supabase_projection_at(code, source, ref.end())
            if projection is None:
                continue
            position, rules, omitted_body = projection
            if omitted_body is not None:
                bodyless.add(omitted_body)
            projections.extend((rule, position) for rule in rules)
    if realtime and members:
        from .supabase_realtime_discovery import channel_evidence

        transports, limited = channel_evidence(code, source, members)
        truncated |= limited
    return projections, bodyless, transports, truncated


PYTHON_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
PYTHON_CALL_BOUNDARIES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)


def repeated_context(node, parents):
    while (parent := parents.get(node)) is not None:
        if isinstance(parent, PYTHON_CALL_BOUNDARIES):
            break
        if isinstance(parent, ast.comprehension):
            container = parents[parent]
            if node is not parent.iter or parent is not container.generators[0]:
                return container
            # The outermost iterable is evaluated once per comprehension execution.
            node = container
            continue
        if isinstance(parent, PYTHON_COMPREHENSIONS):
            return parent
        if isinstance(parent, (ast.For, ast.AsyncFor)) and node is not parent.iter and node not in parent.orelse:
            return parent
        if isinstance(parent, ast.While) and node not in parent.orelse:
            return parent
        node = parent
    return None


def asyncio_gather_imports(tree):
    modules, functions = set(), set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            modules.update(alias.asname or alias.name for alias in node.names if alias.name == "asyncio")
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "asyncio":
            functions.update(alias.asname or alias.name for alias in node.names if alias.name == "gather")
    return modules, functions


def binding_names(node):
    if isinstance(node, ast.Import):
        return tuple(alias.asname or alias.name.split(".")[0] for alias in node.names)
    if isinstance(node, ast.ImportFrom):
        return tuple(alias.asname or alias.name for alias in node.names)
    if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        return (node.id,)
    if isinstance(node, ast.arg):
        return (node.arg,)
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        return (node.name,)
    if isinstance(node, ast.MatchMapping):
        return (node.rest,)
    if (isinstance(node, ast.Attribute) and node.attr == "gather" and isinstance(node.value, ast.Name)
            and isinstance(node.ctx, (ast.Store, ast.Del))):
        return (node.value.id,)
    return ()


def eager_gather(node, modules, functions):
    function = node.func
    if not ((isinstance(function, ast.Name) and function.id in functions)
            or (isinstance(function, ast.Attribute) and function.attr == "gather"
                and isinstance(function.value, ast.Name) and function.value.id in modules)):
        return False
    for argument in node.args:
        if not isinstance(argument, ast.Starred) or not isinstance(argument.value, (ast.ListComp, ast.GeneratorExp)):
            continue
        comprehension = argument.value
        if len(comprehension.generators) == 1 and isinstance(comprehension.elt, ast.Call):
            generator = comprehension.generators[0]
            if not generator.is_async and isinstance(generator.iter, (ast.Name, ast.Attribute)):
                return True
    return False


MODEL_FACTORIES = {"openai": {"OpenAI", "AsyncOpenAI"}, "anthropic": {"Anthropic", "AsyncAnthropic"}}
MODEL_METHODS = {"openai": {("responses", "create"), ("chat", "completions", "create")},
                 "anthropic": {("messages", "create")}}
MODEL_RETRY_ERRORS = {
    provider: {(provider, name) for name in ("APIError", "APIConnectionError", "APITimeoutError", "APIStatusError",
                                            "ConflictError", "InternalServerError", "RateLimitError")}
    for provider in MODEL_FACTORIES
}


def attribute_chain(node):
    members = []
    while isinstance(node, ast.Attribute):
        members.append(node.attr)
        node = node.value
    return node, tuple(reversed(members))


def python_r2_url(value):
    if isinstance(value, ast.Constant) and isinstance(value.value, str):
        matched = R2_URL.fullmatch(value.value)
        return matched is not None and matched["template"] is None
    if not isinstance(value, ast.JoinedStr) or len(value.values) != 3:
        return False
    prefix, account, tail = value.values
    if not (isinstance(prefix, ast.Constant) and prefix.value == "https://"
            and isinstance(account, ast.FormattedValue) and account.conversion == -1 and account.format_spec is None
            and isinstance(tail, ast.Constant) and isinstance(tail.value, str)):
        return False
    root, attributes = attribute_chain(account.value)
    return isinstance(root, ast.Name) and len(attributes) <= 4 and R2_HOST_TAIL.fullmatch(tail.value) is not None


def python_r2_clients(tree, nodes):
    modules, factories = {}, {}
    for statement in tree.body:
        if isinstance(statement, ast.Import):
            modules.update((alias.asname or alias.name, statement.lineno)
                           for alias in statement.names if alias.name == "boto3")
        elif isinstance(statement, ast.ImportFrom) and statement.level == 0 and statement.module == "boto3":
            factories.update((alias.asname or alias.name, statement.lineno)
                             for alias in statement.names if alias.name == "client")
    if not (modules or factories):
        return

    names = modules.keys() | factories.keys() | {"*"}
    bindings = Counter()
    for node in nodes:
        bindings.update(name for name in binding_names(node) if name in names)
        if (isinstance(node, ast.Attribute) and node.attr == "client" and isinstance(node.ctx, (ast.Store, ast.Del))
                and isinstance(node.value, ast.Name) and node.value.id in modules):
            bindings[node.value.id] += 1
    if bindings["*"]:
        return

    for statement in tree.body:
        if not isinstance(statement, (ast.Assign, ast.AnnAssign)) or not isinstance(statement.value, ast.Call):
            continue
        call = statement.value
        name, attributes = attribute_chain(call.func)
        if not isinstance(name, ast.Name) or bindings[name.id] != 1 or attributes not in ((), ("client",)):
            continue
        imported_at = (modules if attributes else factories).get(name.id)
        if imported_at is None or imported_at >= call.lineno or len(call.args) > 1:
            continue
        keywords = {keyword.arg: keyword.value for keyword in call.keywords}
        if None in keywords or len(keywords) != len(call.keywords) or (call.args and "service_name" in keywords):
            continue
        service = call.args[0] if call.args else keywords.get("service_name")
        if isinstance(service, ast.Constant) and service.value == "s3" and python_r2_url(keywords.get("endpoint_url")):
            yield call.lineno


def explicit_retry_setting(call, default):
    if any(keyword.arg is None for keyword in call.keywords):
        return None
    for keyword in call.keywords:
        if keyword.arg == "max_retries":
            value = keyword.value
            if isinstance(value, ast.Constant) and type(value.value) is int and value.value >= 0:
                return value.value > 0
            return None
    return default


def can_repeat_model_call(loop, bindings):
    if isinstance(loop, ast.While):
        return isinstance(loop.test, ast.Constant) and loop.test.value is True
    call = loop.iter
    if (not isinstance(call, ast.Call) or not isinstance(call.func, ast.Name) or call.func.id != "range"
            or bindings["range"] or call.keywords or not 1 <= len(call.args) <= 3):
        return False
    if any(not isinstance(argument, ast.Constant)
           and not (isinstance(argument, ast.UnaryOp) and isinstance(argument.operand, ast.Constant))
           for argument in call.args):
        return False
    try:
        values = [ast.literal_eval(argument) for argument in call.args]
        if any(type(value) is not int for value in values):
            return False
        range(*values)[1]
    except (ValueError, TypeError, IndexError):
        return False
    return True


def model_retry_signals(tree):
    bindings, modified, loops = Counter(), set(), []
    for node in ast.walk(tree):
        bindings.update(binding_names(node))
        if isinstance(node, (ast.For, ast.While)) and len(node.body) == 1 and isinstance(node.body[0], ast.Try):
            loops.append(node)
        if isinstance(node, ast.Attribute) and isinstance(node.ctx, (ast.Store, ast.Del)):
            root, _ = attribute_chain(node)
            if isinstance(root, ast.Name):
                modified.add(root.id)
    if not loops or bindings["*"]:
        return []

    imports, modules, clients = {}, {}, {}

    def unique(name):
        return bindings[name] == 1 and name not in modified

    for statement in tree.body:
        if isinstance(statement, ast.Import):
            for alias in statement.names:
                name = alias.asname or alias.name
                if alias.name in MODEL_FACTORIES and unique(name):
                    modules[name] = alias.name
        if isinstance(statement, ast.ImportFrom) and statement.level == 0 and statement.module in MODEL_FACTORIES:
            for alias in statement.names:
                name = alias.asname or alias.name
                if unique(name):
                    imports[name] = statement.module, alias.name

    def sdk_symbol(expression):
        root, members = attribute_chain(expression)
        if isinstance(root, ast.Name):
            if not members:
                return imports.get(root.id)
            if len(members) == 1 and root.id in modules:
                return modules[root.id], members[0]

    for statement in tree.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            target, value = statement.targets[0], statement.value
        elif isinstance(statement, ast.AnnAssign):
            target, value = statement.target, statement.value
        else:
            continue
        if isinstance(target, ast.Name) and unique(target.id) and isinstance(value, ast.Call):
            factory = sdk_symbol(value.func)
            if factory is not None and factory[1] in MODEL_FACTORIES[factory[0]]:
                clients[target.id] = factory[0], explicit_retry_setting(value, True)
    if not clients:
        return []

    signals = []
    for loop in loops:
        body = loop.body[0]
        if (len(body.body) != 1 or not isinstance(body.body[0], ast.Return)
                or body.finalbody or len(body.handlers) != 1 or not can_repeat_model_call(loop, bindings)):
            continue
        returned = body.body[0].value
        call = returned.value if isinstance(returned, ast.Await) else returned
        if not isinstance(call, ast.Call):
            continue
        receiver, method = attribute_chain(call.func)
        override = None
        if isinstance(receiver, ast.Call):
            override = receiver
            receiver, wrapper = attribute_chain(override.func)
            if wrapper != ("with_options",):
                continue
        if not isinstance(receiver, ast.Name) or receiver.id not in clients:
            continue
        provider, capable = clients[receiver.id]
        if override is not None:
            capable = explicit_retry_setting(override, capable)
        if not capable or method not in MODEL_METHODS[provider]:
            continue
        handler = body.handlers[0]
        if len(handler.body) != 1 or not isinstance(handler.body[0], (ast.Continue, ast.Pass)):
            continue
        caught = handler.type.elts if isinstance(handler.type, ast.Tuple) else (handler.type,)
        if any(error is None
               or (isinstance(error, ast.Name) and error.id == "Exception" and not bindings["Exception"])
               or sdk_symbol(error) in MODEL_RETRY_ERRORS[provider]
               for error in caught):
            signals.append(("nested-model-retry", call.lineno))
    return signals


def python_signals(source):
    tree = ast.parse(source)
    imports = []
    observations = []
    parents = {}
    modules, functions = asyncio_gather_imports(tree) if "asyncio" in source else (set(), set())
    binding_counts = dict.fromkeys(modules | functions | {"*"}, 0) if modules or functions else {}
    for parent in ast.walk(tree):
        for child in ast.iter_child_nodes(parent):
            parents[child] = parent
        if binding_counts:
            for name in binding_names(parent):
                if name in binding_counts:
                    binding_counts[name] += 1
        if isinstance(parent, ast.Import):
            imports.extend((alias.name.split(".")[0], parent.lineno) for alias in parent.names)
        if isinstance(parent, ast.ImportFrom):
            if parent.level:
                prefix = "." * parent.level
                if parent.module:
                    prefix += parent.module
                    imports.append((prefix, parent.lineno))
                    prefix += "."
                imports.extend((prefix + alias.name, parent.lineno) for alias in parent.names if alias.name != "*")
            elif parent.module:
                imports.append((parent.module.split(".")[0], parent.lineno))
    if binding_counts:
        unambiguous = {name for name, count in binding_counts.items() if count == 1 and not binding_counts["*"]}
        modules.intersection_update(unambiguous)
        functions.intersection_update(unambiguous)
    if "try" in source and ("range" in source or "while" in source) and ("openai" in source or "anthropic" in source):
        observations.extend(model_retry_signals(tree))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        if (modules or functions) and eager_gather(node, modules, functions):
            observations.append(("eager-async-gather", node.lineno))
        if not isinstance(node.func, ast.Attribute):
            continue
        attr = node.func.attr
        if attr == "select" and any(isinstance(arg, ast.Constant) and arg.value == "*" for arg in node.args):
            observations.append(("wildcard-select", node.lineno))
        if attr == "create" and isinstance(node.func.value, ast.Attribute):
            if node.func.value.attr in {"completions", "responses", "messages"}:
                observations.append(("provider-call", node.lineno))
        query = attr in {"query", "execute", "select", "fetchall", "request", "rpc"}
        logging = attr in {"info", "debug", "log"}
        if not (query or logging) or (context := repeated_context(node, parents)) is None:
            continue
        observations.append(("loop-query" if query else "loop-logging", node.lineno))
        if query and isinstance(context, ast.While) and isinstance(context.test, ast.Constant) and context.test.value is True:
            observations.append(("unbounded-loop", node.lineno))
    endpoints = []
    if R2_MARKER in source and "boto3" in source:
        endpoints = list(islice(python_r2_clients(tree, parents), MAX_SIGNALS_PER_FILE + 1))
    return imports, observations, endpoints


def local_aliases(source):
    # Accept JSONC comments and trailing commas while preserving string literals.
    stripped = LEX.sub(lambda match: "" if match.group().startswith(("//", "/*")) else match.group(), source)
    stripped = re.sub(r",(?=\s*[}\]])", "", stripped)
    options = json.loads(stripped).get("compilerOptions", {})
    aliases = options.get("paths", {})
    prefix = options.get("baseUrl", ".")
    if not isinstance(aliases, dict) or not isinstance(prefix, str) or Path(prefix).is_absolute():
        return []
    return [(alias, prefix, targets) for alias, targets in list(aliases.items())[:100]
            if alias.count("*") <= 1 and isinstance(targets, list) and
            all(isinstance(item, str) and not Path(item).is_absolute() for item in targets)]


def local_import_prefixes(aliases):
    """Reject impossible aliases only when the complete screen is small."""
    prefixes = set()
    for entries in aliases.values():
        for alias, _, _ in entries:
            prefix = alias.partition("*")[0]
            if not prefix:
                return None
            prefixes.add(prefix)
            if len(prefixes) > MAX_ALIAS_PREFIXES:
                return None
    return ("./", "../", *sorted(prefixes))


def resolve_import(directory, module, aliases, root, names):
    targets = [(directory, module)] if module.startswith(("./", "../")) else []
    if not targets:
        for parent in chain((directory,), directory.parents):
            if parent in aliases:
                for alias, prefix, destinations in aliases[parent]:
                    left, star, right = alias.partition("*")
                    if star:
                        if not module.startswith(left) or not module.endswith(right) or len(module) < len(left) + len(right):
                            continue
                        inner = module[len(left):len(module) - len(right)]
                    elif module == left:
                        inner = ""
                    else:
                        continue
                    targets.extend((parent / prefix, dest.replace("*", inner)) for dest in destinations[:8])
                break
            if parent == root:
                break
    for parent, relative in targets:
        candidate = Path(os.path.normpath(parent / relative))
        if not candidate.is_relative_to(root):
            continue
        location = candidate.relative_to(root).as_posix()
        candidates = [location] + [location + extension for extension in sorted(CODE)]
        candidates += [location + "/index" + extension for extension in sorted(CODE)]
        for name in candidates:
            if name in names:
                return name
    return None


def resolve_python_import(path, module, root, names):
    suffix = module.lstrip(".")
    level = len(module) - len(suffix)
    if not 0 < level <= len(path.relative_to(root).parts) or not suffix:
        return None
    location = path.parents[level - 1].joinpath(*suffix.split(".")).relative_to(root).as_posix()
    return next((name for name in (location + "/__init__.py", location + ".py") if name in names), None)


def scan(root, base=None, *, focus=False, brief=None):
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError("scan target must be a directory")
    if focus and base is None:
        raise ValueError("focused scan requires a Git base")
    changes = changed_paths(root, base) if base is not None else None
    paths, truncated = focused_candidates(root, changes) if focus else candidates(root)
    build_graph = brief is None
    names = {path.relative_to(root).as_posix() for path in paths} if build_graph else set()
    nodes = {}
    edges = set()
    findings = []
    providers = defaultdict(set)
    skipped = 0
    aliases = {}
    alias_file_sizes = {}
    if build_graph:
        for path in paths:
            if path.name == "tsconfig.json":
                source = read_source(path)
                alias_file_sizes[path] = None if source is None else len(source.encode("utf-8"))
                try:
                    if source is not None:
                        aliases[path.parent] = local_aliases(source)
                except (ValueError, AttributeError, RecursionError):
                    pass
    import_screen = local_import_prefixes(aliases) if build_graph else None
    hosting_roots = {}
    cron_configs = {}
    schedule_configs = {}
    custom_routing = set()
    vercel_images = []
    vercel_images_omitted = 0
    next_images = []
    next_images_omitted = 0
    wrangler_reports = {name: [] for name in WRANGLER_PRODUCTS}
    wrangler_omitted = dict.fromkeys(WRANGLER_PRODUCTS, 0)
    package_imports = {}
    pending_package_imports = set()

    @lru_cache(maxsize=512)
    def project_import(directory, module):
        return resolve_import(directory, module, aliases, root, names)

    def edge(source, target, relationship):
        edges.add((source, target, relationship))

    def import_edge(file_id, imported):
        target = "file:" + imported
        nodes[file_id] = "file"
        nodes[target] = "file"
        edge(file_id, target, "imports")

    def signal(name, line, provider, kind, *, include_meters=True):
        providers[provider.name].add((name, line, kind))
        if not build_graph:
            return
        source_id = "file:" + name
        node_id = "service:" + provider.name
        nodes.setdefault(source_id, "file")
        nodes[node_id] = "service"
        edge(source_id, node_id, kind)
        for meter in provider.meters if include_meters else ():
            meter_id = "meter:" + provider.name + "/" + meter
            nodes[meter_id] = "meter"
            edge(node_id, meter_id, "possible-meter")

    vercel = next(provider for provider in PROVIDERS if provider.name == "vercel")
    link = root / ".vercel"
    if not focus and link.is_dir() and not link.is_symlink():
        for filename in ("project.json", "repo.json"):
            candidate = link / filename
            if candidate.is_file() and not candidate.is_symlink():
                signal(".vercel/" + filename, 1, vercel, "local-link")
                hosting_roots[root] = vercel
    scanned = 0
    total_bytes = 0
    for path in paths:
        scanned += 1
        name = path.relative_to(root).as_posix()
        file_id = "file:" + name
        observations = []
        imports = []
        if path in alias_file_sizes:
            # The alias pass already used the contents. Retain the size and path evidence.
            size = alias_file_sizes[path]
            source = None if size is None else ""
        else:
            source = read_source(path)
            size = None if source is None else len(source.encode("utf-8"))
        if build_graph and path.name in ROUTING_FILES and path.stem == "next.config":
            if source is None or NEXT_ROUTING.search(source):
                custom_routing.add(path.parent)
        if size is None:
            skipped += 1
            continue
        total_bytes += size
        if total_bytes > MAX_SCAN_BYTES:
            truncated = True
            break
        for provider in PROVIDERS:
            for config in provider.configs:
                if name == config or name.endswith("/" + config):
                    signal(name, 1, provider, "configuration")
                    if build_graph and provider.name == "vercel":
                        hosting_roots[path.parent] = provider
                        try:
                            config_data = json.loads(source)
                            if not isinstance(config_data, dict):
                                continue
                            if "images" in config_data:
                                from .vercel_images import MAX_DECLARATIONS, declared_images

                                if len(vercel_images) < MAX_DECLARATIONS:
                                    vercel_images.append(dict(declared_images(config_data), path=name))
                                else:
                                    vercel_images_omitted += 1
                            crons = config_data.get("crons")
                            if isinstance(crons, list) and crons:
                                nodes["schedule:" + name] = "schedule"
                                edge("schedule:" + name, file_id, "configured-in")
                                cron_configs[path.parent] = (name, len(crons), crons[:MAX_SIGNALS_PER_FILE])
                                if len(crons) > MAX_SIGNALS_PER_FILE:
                                    truncated = True
                            schedules = config_data.get("schedules")
                            if isinstance(schedules, dict) and schedules:
                                nodes["schedule-beta:" + name] = "schedule"
                                edge("schedule-beta:" + name, file_id, "configured-in")
                                entries = list(islice(schedules.items(), MAX_SIGNALS_PER_FILE))
                                schedule_configs[path.parent] = (name, len(schedules), entries,
                                                                 config_data.get("functions"))
                                if len(schedules) > MAX_SIGNALS_PER_FILE:
                                    truncated = True
                            if any(config_data.get(key) for key in ("rewrites", "redirects", "routes")):
                                custom_routing.add(path.parent)
                        except (ValueError, RecursionError):
                            pass
        if path.name in WRANGLER_CONFIGS:
            from .wrangler import wrangler_declarations

            limits = {kind: 64 - len(rows) if build_graph else 0 for kind, rows in wrangler_reports.items()}
            r2, configured, settings = wrangler_declarations(path.name, source, limits)
            if r2:
                signal(name, 1, CLOUDFLARE_R2, "r2-binding")
            for product, count in configured.items():
                if count:
                    provider, evidence_kind = WRANGLER_PRODUCTS[product]
                    signal(name, 1, provider, evidence_kind, include_meters=product != "durable_exports")
                    if build_graph:
                        rows = settings[product]
                        wrangler_reports[product].extend(dict(row, path=name) for row in rows)
                        wrangler_omitted[product] += count - len(rows)
        if path.name == "package.json":
            try:
                data = json.loads(source)
                if build_graph and isinstance(data, dict) and "imports" in data:
                    from .node_imports import local_imports

                    mappings, limited = local_imports(data["imports"], MAX_SIGNALS_PER_FILE)
                    if any(mappings):
                        package_imports[path.parent] = mappings
                    truncated |= limited
                for group in ("dependencies", "optionalDependencies", "devDependencies"):
                    deps = data.get(group, {})
                    if isinstance(deps, dict):
                        for package in deps:
                            for provider in provider_for(package):
                                signal(name, 1, provider, group)
            except (ValueError, AttributeError, RecursionError):
                skipped += 1
        elif path.suffix == ".py":
            try:
                imports, observations, endpoints = python_signals(source)
                truncated |= len(endpoints) > MAX_SIGNALS_PER_FILE
                for line in endpoints[:MAX_SIGNALS_PER_FILE]:
                    signal(name, line, CLOUDFLARE_R2, "s3-endpoint")
            except (SyntaxError, ValueError, RecursionError):
                skipped += 1
        elif path.suffix in JS_CODE and any(marker in source for marker in JS_SOURCE_MARKERS):
            code = masked_js(source)
            starts = [0] + [match.end() for match in re.finditer("\n", code)]
            if "from" in source or "import" in source or "require" in source:
                imports = [(match[1], bisect_right(starts, match.start())) for match in islice(
                    (match for match in IMPORT.finditer(source) if not code[match.start()].isspace()),
                    MAX_SIGNALS_PER_FILE + 1
                )]
            if build_graph and "next/image" in source:
                for declaration in NEXT_IMAGE_IMPORT.finditer(source):
                    if code[declaration.start()].isspace():
                        continue
                    if named := declaration["named"]:
                        bindings = (JS_IMPORT_NAME.fullmatch(token.strip()) for token in named.split(","))
                        if not any(binding and binding[1] == "getImageProps" for binding in bindings):
                            continue
                    if len(next_images) < 64:
                        next_images.append(dict(path=name, line=bisect_right(starts, declaration.start())))
                    else:
                        next_images_omitted += 1
            if R2_MARKER in source and "@aws-sdk/client-s3" in source:
                clients = list(islice(r2_client_bindings(code, source), MAX_SIGNALS_PER_FILE + 1))
                truncated |= len(clients) > MAX_SIGNALS_PER_FILE
                for client in clients[:MAX_SIGNALS_PER_FILE]:
                    if r2_client_endpoint(code, source, client.end()):
                        signal(name, bisect_right(starts, client.start()), CLOUDFLARE_R2, "s3-endpoint")
            if "process.env." in code:
                for provider in PROVIDERS:
                    if provider.env_prefix:
                        env_ref = re.search(r"\bprocess\.env\.(?:NEXT_PUBLIC_)?" + provider.env_prefix +
                                            r"(?:_[A-Z0-9_]+)?\b", code)
                        if env_ref:
                            signal(name, bisect_right(starts, env_ref.start()), provider, "environment-reference")
            if "for" in code or ".map" in code:
                iterations = list(islice(JS_ITERATION.finditer(code), MAX_SIGNALS_PER_FILE + 1))
                if len(iterations) > MAX_SIGNALS_PER_FILE:
                    truncated = True
                observations.extend(("loop-query", bisect_right(starts, marker.start()))
                                    for marker in iterations[:MAX_SIGNALS_PER_FILE] if js_loop_query(code, source, marker))
            if "setInterval" in code:
                timers = list(islice(JS_TIMER.finditer(code), MAX_SIGNALS_PER_FILE + 1))
                if len(timers) > MAX_SIGNALS_PER_FILE:
                    truncated = True
                observations.extend(("network-timer", bisect_right(starts, marker.start()))
                                    for marker in timers[:MAX_SIGNALS_PER_FILE] if js_timer_network(code, source, marker))
            if "refetchIntervalInBackground" in source and "@tanstack/react-query" in source:
                from .tanstack import background_polling_sites

                observations.extend(("background-query-polling", bisect_right(starts, position))
                                    for position in islice(background_polling_sites(source, code), MAX_SIGNALS_PER_FILE + 1))
            if "blockConcurrencyWhile" in code and "cloudflare:workers" in source:
                from .durable_gates import gated_external_waits

                observations.extend(("durable-object-external-gate", bisect_right(starts, position))
                                    for position in islice(gated_external_waits(source, code), MAX_SIGNALS_PER_FILE + 1))
            if "generateStaticParams" in code and "fetch" in code:
                from .next_build import build_fetches

                observations.extend(("static-build-fetch", bisect_right(starts, position))
                                    for position in islice(build_fetches(name, source, code), MAX_SIGNALS_PER_FILE + 1))
            projections, bodyless = (), ()
            if "@supabase/" in source and ("select" in code or "channel" in code):
                projections, bodyless, transports, limited = supabase_operations(code, source)
                truncated |= limited
                for position, provider, evidence_kind in transports:
                    signal(name, bisect_right(starts, position), provider, evidence_kind)
            for rule, (markers, pattern) in JS_PATTERNS.items():
                if rule == "dynamic-page" and not PAGE.search(name):
                    continue
                if rule == "image-transform" and not ROUTE.search(name):
                    continue
                if rule == "loop-logging" and "console." not in code:
                    continue
                if not any(marker in code for marker in markers):
                    continue
                observations.extend((rule, bisect_right(starts, match.start())) for match in
                                    islice(pattern.finditer(code), MAX_SIGNALS_PER_FILE + 1)
                                    if rule != "wildcard-select" or match.start() not in bodyless)
            observations.extend((rule, bisect_right(starts, position)) for rule, position in projections)
        if path.suffix in JS_CODE and path.stem in {"middleware", "proxy"} and name.count("/") <= 1:
            observations.append(("broad-middleware", 1))
        if build_graph and (ROUTE.search(name) or PAGE.search(name)):
            nodes[file_id] = "file"
            nodes["entry:" + name] = "entrypoint"
            edge("entry:" + name, file_id, "implemented-in")
        if len(imports) > MAX_SIGNALS_PER_FILE or len(observations) > MAX_SIGNALS_PER_FILE:
            truncated = True
        for package, line in imports[:MAX_SIGNALS_PER_FILE]:
            for provider in provider_for(package):
                signal(name, line, provider, "import")
            if package == "@vercel/schedules":
                signal(name, line, vercel, "schedule-sdk")
            if not build_graph:
                continue
            imported = None
            if path.suffix == ".py" and package.startswith("."):
                imported = resolve_python_import(path, package, root, names)
            elif import_screen is None or package.startswith(import_screen):
                imported = project_import(path.parent, package)
            if imported:
                import_edge(file_id, imported)
            elif package.startswith("#"):
                if len(pending_package_imports) < MAX_ENTRIES:
                    pending_package_imports.add((path.parent, file_id, line, package))
                else:
                    truncated = True
        if changes is not None and name not in changes:
            continue
        for rule, line in sorted(set(observations[:MAX_SIGNALS_PER_FILE])):
            if len(findings) >= 20_000:
                truncated = True
                break
            if build_graph:
                nodes[file_id] = "file"
                operation_id = f"operation:{name}:{line}:{rule}"
                nodes[operation_id] = "operation"
                edge(file_id, operation_id, "contains-signal")
            confidence, impact, effort, evidence, scaling, alternative, tradeoff, validation = RULES[rule]
            findings.append(dict(rule=rule, path=name, line=line, confidence=confidence, impact=impact,
                                 effort=effort, evidence=evidence, scaling=scaling, alternative=alternative,
                                 tradeoff=tradeoff, validation=validation))
    if package_imports and pending_package_imports:
        from .node_imports import imported_target, nearest_package

        @lru_cache(maxsize=512)
        def scope(directory):
            return nearest_package(directory, root)

        for directory, file_id, line, package in sorted(pending_package_imports):
            owner = scope(directory)
            mapped = imported_target(package_imports.get(owner), package)
            if mapped is None:
                continue
            kind, target = mapped
            if kind == "package":
                for provider in provider_for(target):
                    signal(file_id.removeprefix("file:"), line, provider, "package-import")
            else:
                relative_target = (owner / target).relative_to(root).as_posix()
                if relative_target in names:
                    import_edge(file_id, relative_target)
    for node in nodes:
        if nodes[node] != "entrypoint":
            continue
        path = root / node.removeprefix("entry:")
        for parent in path.parents:
            if parent in hosting_roots:
                edge(node, "service:" + hosting_roots[parent].name, "possible-host")
                break
            if parent == root:
                break
    cron_jobs, beta_jobs = [], []
    if cron_configs or schedule_configs:
        from .schedules import attribute_beta, attribute_legacy, routes_by_project

        complete = not (focus or truncated)
        project_roots = {path.parent for path in paths if path.name == "vercel.json"}
        routes = routes_by_project(
            root, cron_configs.keys() | schedule_configs.keys(), project_roots, custom_routing,
            (node for node in nodes if nodes[node] == "entrypoint")) if complete else {}
        cron_jobs, legacy_targets = attribute_legacy(cron_configs, routes)
        beta_jobs, beta_targets, private = attribute_beta(root, schedule_configs, routes, project_roots, names,
                                                          complete=complete)
        edges.update(legacy_targets | beta_targets)
        for path in private:
            nodes["file:" + path] = "file"
            nodes["entry:" + path] = "entrypoint"
            edge("entry:" + path, "file:" + path, "implemented-in")
            edge("entry:" + path, "service:vercel", "possible-host")
    rank = {"high": 2, "medium": 1, "low": 0}
    findings.sort(key=lambda item: (-rank[item["impact"]] - rank[item["confidence"]],
                                    rank[item["effort"]], item["path"], item["line"], item["rule"]))
    report = {
        "version": 1, "scope": "changed-files" if focus else "repository", "files": scanned, "skipped": skipped, "truncated": truncated,
        "changed_paths": sorted(changes) if changes is not None else None,
        "providers": {name: [dict(path=path, line=line, kind=kind) for path, line, kind in sorted(signals)]
                      for name, signals in sorted(providers.items())},
        "graph": {"nodes": [dict(id=key, kind=kind) for key, kind in sorted(nodes.items())],
                  "edges": [dict(source=s, target=t, relationship=r) for s, t, r in sorted(edges)]},
        "findings": findings,
    }
    if focus:
        reasons = wider_review(changes)
        if reasons:
            report["review_reasons"] = reasons
    if cron_jobs:
        report["cron_jobs"] = cron_jobs
    if beta_jobs:
        report["vercel_schedules"] = beta_jobs
    if vercel_images:
        report["vercel_image_optimization"] = vercel_images
    if vercel_images_omitted:
        report["vercel_image_optimization_omitted"] = vercel_images_omitted
    if next_images:
        report["next_image_imports"] = next_images
    if next_images_omitted:
        report["next_image_imports_omitted"] = next_images_omitted
    for product, rows in wrangler_reports.items():
        if rows:
            report[f"cloudflare_{product}"] = rows
        if wrangler_omitted[product]:
            report[f"cloudflare_{product}_omitted"] = wrangler_omitted[product]
    return report if build_graph else brief_scan(report, brief)


def brief_scan(report, limit):
    if type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("brief finding limit must be 1–20")
    fields = ("path", "line", "rule", "confidence", "impact", "evidence")
    findings = report["findings"]
    brief = {key: report[key] for key in ("version", "scope", "files", "skipped", "truncated")}
    if "review_reasons" in report:
        brief["review_reasons"] = report["review_reasons"]
    return dict(brief, providers=sorted(report["providers"]), finding_count=len(findings),
                omitted=max(0, len(findings) - limit),
                changed_count=None if report["changed_paths"] is None else len(report["changed_paths"]),
                findings=[{key: finding[key] for key in fields} for finding in findings[:limit]])
