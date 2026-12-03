"""Find narrow source evidence of external waits inside Durable Object gates."""

from itertools import islice
import re

from .discovery import JS_IMPORT_NAME, JS_NAME, JS_SPACE, MAX_SIGNALS_PER_FILE, js_boundary

CLASS_LIMIT = 32768
WORKERS_IMPORT = re.compile(
    r"""\bimport\s*\{(?P<names>[^{}]{1,512})\}\s*from\s*(?P<quote>['"])cloudflare:workers(?P=quote)"""
)
OBJECT_CLASS = re.compile(rf"\bclass\s+{JS_NAME}\s+extends\s+(?P<base>{JS_NAME})(?:\s*<[^{{}};\n]{{1,128}}>)?\s*\{{")
METHOD = re.compile(
    r"(?P<site>\b(?P<static>static\s+)?async\s+fetch)(?=\s*\()|(?P<open>[({\[])|(?P<close>[)}\]])"
)
GATE = re.compile(
    r"(?P<site>\b(?:return|await)\s+(?P<receiver>this\s*\.\s*ctx\s*\.\s*blockConcurrencyWhile))(?=\s*\()"
    r"|(?P<open>[({\[])|(?P<close>[)}\]])"
)
METHOD_BODY = re.compile(r"\s*(?::\s*[\w.$<>, \[\]|]{1,128})?\s*\{")
CALLBACK = re.compile(r"\s*\(\s*async\s*\(\s*\)\s*=>\s*\{")
AWAIT_FETCH = re.compile(
    rf"\s*(?:(?:const|let|var)\s+{JS_NAME}\s*=\s*|return\s+)?await\s+"
    rf"(?:(?P<qualified>globalThis\s*\.\s*fetch)|(?P<bare>fetch)|this\s*\.\s*env\s*\.\s*{JS_NAME}\s*\.\s*fetch)\s*\("
)
SHADOW = re.compile(
    r"\b(?:const|let|var|function|class)\s+(?:fetch|globalThis)\b"
    r"|\b(?:import|const|let|var)\s*\{[^{}]{0,256}\b(?:fetch|globalThis)\b"
    r"|(?:[,(])\s*(?:fetch|globalThis)(?=\s*[:),=])"
)


def direct_sites(pattern, code, start, end):
    depth = 0
    for match in pattern.finditer(code, start, end):
        if match["open"]:
            depth += 1
        elif match["close"]:
            depth -= 1
        elif not depth:
            yield match


def class_bindings(source, code):
    for match in WORKERS_IMPORT.finditer(source):
        if not code[match.start()].isspace():
            start, end = match.span("names")
            for token in code[start:end].split(","):
                specifier = JS_IMPORT_NAME.fullmatch(token.strip())
                if specifier and specifier[1] == "DurableObject":
                    yield specifier[2] or specifier[1]


def starts_statement(code, floor, at):
    previous = at - 1
    while previous >= floor and code[previous].isspace():
        previous -= 1
    return previous < floor or code[previous] in ";}"


def gated_external_waits(source, code):
    bases = set(class_bindings(source, code))
    if not bases:
        return
    allow_global = not SHADOW.search(code) and r"\u" not in code
    for definition in islice(OBJECT_CLASS.finditer(code), MAX_SIGNALS_PER_FILE):
        if definition["base"] not in bases:
            continue
        cap = min(len(code), definition.end() + CLASS_LIMIT)
        close = js_boundary(code, definition.end(), cap, "}")
        if close in (None, cap):
            continue
        for method in direct_sites(METHOD, code, definition.end(), close):
            if method["static"]:
                continue
            args = JS_SPACE.match(code, method.end()).end() + 1
            end_args = js_boundary(code, args, close, ")")
            body = METHOD_BODY.match(code, end_args + 1, close) if end_args is not None else None
            if body is None:
                continue
            end_body = js_boundary(code, body.end(), close, "}")
            if end_body in (None, close):
                continue
            for gate in direct_sites(GATE, code, body.end(), end_body):
                if not starts_statement(code, body.end(), gate.start()):
                    continue
                callback = CALLBACK.match(code, gate.end(), end_body)
                if callback is not None and (wait := AWAIT_FETCH.match(code, callback.end(), end_body)):
                    if allow_global or not (wait["bare"] or wait["qualified"]):
                        yield gate.start("receiver")
