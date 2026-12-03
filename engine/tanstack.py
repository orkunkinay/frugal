"""Find explicit positive background polling on direct TanStack React hooks."""

from itertools import islice
import re

from .discovery import (
    JS_IDENTIFIER, JS_IMPORT_NAME, JS_SPACE, MAX_SIGNALS_PER_FILE, js_boundary,
    top_level_bindings, uncomment_js,
)

NAMED_QUERY_IMPORT = re.compile(
    r"""\bimport\s*\{(?P<names>[^{}]{1,512})\}\s*from\s*(?P<quote>['"])@tanstack/react-query(?P=quote)"""
)
INTERVAL = re.compile(r"([1-9][0-9]{0,9})(?:\s*\*\s*([1-9][0-9]{0,9}))?")
MAX_TIMER_DELAY = 2**31 - 1
MAX_OPTIONS_CHARS = 2048


def enabled_interval(raw):
    parts = INTERVAL.fullmatch(raw)
    if not parts:
        return False
    return int(parts[1]) * int(parts[2] or 1) <= MAX_TIMER_DELAY


def configuration(code, source, opening):
    limit = min(len(code), opening + MAX_OPTIONS_CHARS)
    end = js_boundary(code, opening + 1, limit, "}")
    if end is None or end == limit:
        return False
    following = JS_SPACE.match(code, end + 1, limit).end()
    if code[following:following + 1] == ",":
        following = JS_SPACE.match(code, following + 1, limit).end()
    if following == limit or code[following:following + 1] != ")":
        return False

    fields = {}
    start = opening + 1
    while start < end:
        stop = js_boundary(code, start, end, ",")
        if stop is None:
            return False
        field = uncomment_js(source[start:stop]).strip()
        start = stop + 1
        if not field:
            continue
        raw_key, colon, value = (part.strip() for part in field.partition(":"))
        key = raw_key
        if len(key) >= 2 and key[0] in "'\"" and key[-1] == key[0]:
            key = key[1:-1]
        if not JS_IDENTIFIER.fullmatch(key) or key in fields or key == "__proto__":
            return False
        fields[key] = value if colon else None
    return (fields.get("refetchIntervalInBackground") == "true"
            and fields.get("enabled", "true") == "true"
            and enabled_interval(fields.get("refetchInterval") or ""))


def imported_hooks(source, code):
    imports = (match for match in NAMED_QUERY_IMPORT.finditer(source) if not code[match.start()].isspace())
    for match in islice(top_level_bindings(code, imports), MAX_SIGNALS_PER_FILE):
        start, end = match.span("names")
        for raw in code[start:end].split(","):
            part = JS_IMPORT_NAME.fullmatch(raw.strip())
            if part and part[1] == "useQuery":
                yield part[2] or part[1], match.start(), match.end()


def direct_hook_calls(code, name, start, end):
    identifier = re.compile(rf"(?<![\w$]){re.escape(name)}(?![\w$])")
    calls = []
    for index, match in enumerate(islice(identifier.finditer(code), MAX_SIGNALS_PER_FILE + 2)):
        if index > MAX_SIGNALS_PER_FILE:
            return ()
        at = match.start()
        if start <= at < end:
            continue
        opening = JS_SPACE.match(code, match.end()).end()
        if code[opening:opening + 1] != "(":
            return ()
        prior = at - 1
        while prior >= 0 and code[prior].isspace():
            prior -= 1
        if prior >= 0 and code[prior] in ".?":
            return ()
        word_start = prior
        while word_start >= 0 and (code[word_start].isalnum() or code[word_start] in "_$"):
            word_start -= 1
        if code[word_start + 1:prior + 1] in {"function", "new"}:
            return ()
        calls.append((at, JS_SPACE.match(code, opening + 1).end()))
    return calls


def background_polling_sites(source, code):
    if r"\u" in code:
        return
    for name, start, end in islice(imported_hooks(source, code), 16):
        for call, opening in direct_hook_calls(code, name, start, end):
            if code[opening:opening + 1] == "{" and configuration(code, source, opening):
                yield call
