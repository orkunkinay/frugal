"""Recognize a small set of direct HTTP calls in Next.js build-time route exports."""

import re

from .discovery import JS_NAME, js_boundary, top_level_bindings

BUILD_BODY_LIMIT = 16 * 1024
BUILD_ROUTE = re.compile(
    r"(?:^|/)app/(?:[^/]+/)*(?:\[(?:\.\.\.)?[A-Za-z0-9_-]+\]|\[\[\.\.\.[A-Za-z0-9_-]+\]\])/"
    r"(?:[^/]+/)*(?:page|layout|route)\.[^.]+$"
)
GENERATOR = re.compile(r"(?<![\w$.])export\s+(?:async\s+)?function\s+generateStaticParams\s*\(")
BODY = re.compile(r"\s*(?::\s*[\w.$<>, \[\]|]{1,128})?\s*\{")
BUILTIN = r"(?:fetch|globalThis)"
SHADOW = re.compile(
    rf"\b(?:const|let|var|function|class|import)\s+(?:\*\s+as\s+)?{BUILTIN}\b"
    rf"|\bimport\s+(?:{JS_NAME}\s*,\s*)?\{{[^{{}}]{{0,512}}\b{BUILTIN}\b"
    rf"|\b(?:const|let|var)\s+(?:\{{[^{{}}]{{0,512}}|\[[^\[\]]{{0,512}})\b{BUILTIN}\b"
    rf"|(?:[,(])\s*{BUILTIN}(?=\s*[:),=])"
    rf"|(?<![\w$])(?:(?:globalThis\s*\.\s*)?fetch|globalThis)\s*=(?!=|>)"
)
DIRECT_FETCH = re.compile(
    rf"(?:^|(?<=;))[ \t]*(?:(?:const|let|var)\s+{JS_NAME}\s*=\s*|return\s+)?"
    r"(?:await\s+)?(?P<callee>(?:globalThis\s*\.\s*)?fetch)\s*\(",
    re.MULTILINE,
)
HTTP_ARGUMENT = re.compile(r"""\s*['"`]https?://[^\s'"`]+""", re.IGNORECASE)


def build_fetches(path, source, code):
    if not BUILD_ROUTE.search(path) or r"\u" in code or SHADOW.search(code):
        return
    for generator in top_level_bindings(code, GENERATOR.finditer(code)):
        limit = min(len(code), generator.end() + BUILD_BODY_LIMIT)
        close = js_boundary(code, generator.end(), limit, ")")
        if close is None or close == limit or re.search(rf"\b{BUILTIN}\b", code[generator.end():close]):
            continue
        body = BODY.match(code, close + 1, limit)
        if body is None:
            continue
        end = js_boundary(code, body.end(), limit, "}")
        if end is None or end == limit:
            continue
        contents = code[body.end():end]
        for match in top_level_bindings(contents, DIRECT_FETCH.finditer(contents)):
            if HTTP_ARGUMENT.match(source, body.end() + match.end(), end):
                yield body.end() + match.start("callee")
