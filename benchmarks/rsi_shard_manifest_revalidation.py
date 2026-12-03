"""Compare one reviewed shard manifest with per-shard HTTP conditional reads."""

from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run
from benchmarks.rsi_publication_transfer_encoding import compact_json

SUITE = "shard-manifest-revalidation"
PROTOCOL = "rsi/shard-manifest-protocol-v1.json"
HARNESS = "benchmarks/rsi_shard_manifest_revalidation.py"
INPUTS = ("benchmarks/rsi_publication_transfer_encoding.py",)
SCOPE = "public-fixture"
GENERATION = "generation-2"


def digest(data):
    return sha256(data).hexdigest()


def records(group, edition):
    return compact_json([f"{group}-item-{item}-{edition}" for item in range(18)])


def fixture(settings):
    groups = [f"collection-{index:02}" for index in range(settings["groups"])]
    previous = {group: records(group, 1) for group in groups}
    active = dict(previous)
    for group in groups[:settings.get("changes", 0)]:
        active[group] = records(group, 2)
    if settings.get("remove", False):
        active.pop(groups[-1])
    memory = {} if settings.get("cold", False) else {
        (SCOPE, key): (digest(body), body) for key, body in previous.items()
    }
    if settings.get("corrupt_memory", False):
        key = (SCOPE, groups[0])
        memory[key] = (memory[key][0], compact_json(["corrupt-local-cache"]))
    listed = sorted(active)
    if settings.get("omit_entry", False):
        listed.pop()
    broken = groups[-1] if settings.get("corrupt_origin", False) else None
    if broken is not None:
        active[broken] = records(broken, 3)
    return active, memory, listed, broken


class CountedWriter:
    def __init__(self, writer, counters):
        self.writer = writer
        self.counters = counters

    def write(self, data):
        written = self.writer.write(data)
        self.counters["response_bytes"] += written
        return written

    def __getattr__(self, name):
        return getattr(self.writer, name)


@contextmanager
def server_for(active, listed, broken, counters):
    digests = {group: digest(body) for group, body in active.items()}
    manifest = compact_json(dict(generation=GENERATION, groups={group: digests[group] for group in listed}))
    index = compact_json(dict(generation=GENERATION, groups=listed))

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            counters["requests"] += 1
            if self.headers.get("X-Fixture-Scope") != SCOPE:
                self.reply(403, b"")
            elif self.path in ("/index", "/manifest"):
                self.reply(200, index if self.path == "/index" else manifest)
            elif self.headers.get("X-Fixture-Generation") != GENERATION:
                self.reply(409, b"")
            else:
                group = self.path.removeprefix("/group/")
                tag = '"' + digests[group] + '"'
                if self.headers.get("If-None-Match") == tag:
                    counters["not_modified"] += 1
                    self.reply(304, b"", tag)
                else:
                    body = active[group] if group != broken else compact_json(["incorrect-upstream-content"])
                    self.reply(200, body, tag)

        def reply(self, status, body, tag=None):
            writer = self.wfile
            self.wfile = CountedWriter(writer, counters)
            try:
                self.send_response(status)
                if status != 304:
                    self.send_header("Content-Length", str(len(body)))
                if tag is not None:
                    self.send_header("ETag", tag)
                self.end_headers()
                if body:
                    self.wfile.write(body)
                counters["body_bytes"] += len(body)
            finally:
                self.wfile = writer

        def log_message(self, *args):
            return

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .005})
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join(timeout=2)


def transfer(connection, path, headers):
    connection.request("GET", path, headers=headers)
    response = connection.getresponse()
    body = response.read()
    if response.status == 304 and (body or response.getheader("Content-Length") is not None):
        raise ValueError("fixture 304 must omit Content-Length and the body")
    return response.status, response.getheader("ETag"), body


def from_origin(port, memory, use_manifest, scope):
    connection = HTTPConnection("127.0.0.1", port, timeout=2)
    headers = {"X-Fixture-Scope": scope}
    updated = {}
    local_checks = 0
    try:
        status, _, body = transfer(connection, "/manifest" if use_manifest else "/index", headers)
        if status != 200:
            return None, local_checks, "scope-denied"
        metadata = json.loads(body)
        headers["X-Fixture-Generation"] = metadata["generation"]
        for group in metadata["groups"]:
            cached = memory.get((scope, group))
            if cached is not None:
                local_checks += len(cached[1])
                if cached[0] != digest(cached[1]):
                    cached = None
            if use_manifest and cached is not None and cached[0] == metadata["groups"][group]:
                updated[group] = cached[1]
                continue
            request = dict(headers)
            if not use_manifest and cached is not None:
                request["If-None-Match"] = '"' + cached[0] + '"'
            status, tag, body = transfer(connection, "/group/" + group, request)
            if status == 304 and cached is not None:
                updated[group] = cached[1]
                continue
            if status != 200:
                return None, local_checks, "unavailable"
            expected = metadata["groups"][group] if use_manifest else tag.strip('"')
            if digest(body) != expected:
                return None, local_checks, "corrupt-response"
            updated[group] = body
    finally:
        connection.close()
    return updated, local_checks, None


def observe(settings, use_manifest):
    active, memory, listed, broken = fixture(settings)
    counters = dict(requests=0, body_bytes=0, response_bytes=0, not_modified=0)
    scope = "foreign-fixture" if settings.get("deny", False) else SCOPE
    with server_for(active, listed, broken, counters) as port:
        collected, local_checks, failure = from_origin(port, memory, use_manifest, scope)
    # A separate complete inventory is authoritative for release.
    if collected is not None and collected != active:
        failure = "incomplete-publication"
    released = collected is not None and failure is None
    result_digest = digest(compact_json({group: json.loads(body) for group, body in collected.items()})) if released else None
    return dict(**counters, released=released, reason=failure, result_sha256=result_digest,
                cached_bytes_checked=local_checks, prior_retained=not released and bool(memory))


def measure(contract):
    use_manifest = "--baseline-only" not in sys.argv
    return {name: observe(settings, use_manifest) for name, settings in contract["cases"].items()}


def compare(rows, baseline, contract):
    for name, expected in contract["criteria"].items():
        prior, row = baseline[name], rows[name]
        if [prior["requests"], row["requests"]] != expected["requests"]:
            return False
        if any(result["reason"] != expected["reason"] or result["released"] != (expected["reason"] is None)
               for result in (prior, row)):
            return False
        if (row["result_sha256"] != prior["result_sha256"] or row["prior_retained"] != prior["prior_retained"]
                or row["prior_retained"] != (expected["reason"] is not None)):
            return False
        if row["not_modified"] != 0 or row["cached_bytes_checked"] != prior["cached_bytes_checked"]:
            return False
        direction = expected.get("response_bytes")
        delta = row["response_bytes"] - prior["response_bytes"]
        if direction is not None and not {"lower": delta < 0, "higher": delta > 0}[direction]:
            return False
    return rows["warm-stable"]["body_bytes"] > baseline["warm-stable"]["body_bytes"]


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, inputs=INPUTS, description=__doc__)
