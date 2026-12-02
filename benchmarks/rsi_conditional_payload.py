"""Measure payload revalidation at a local HTTP boundary, including publication work."""

from hashlib import sha256
from http.client import HTTPConnection
from json import dumps
from pathlib import Path
import sys
from threading import Thread
from wsgiref.simple_server import WSGIRequestHandler, make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen import run

SUITE = "conditional-payload-work-transfer"
PROTOCOL = "rsi/conditional-payload-protocol-v1.json"
HARNESS = "benchmarks/rsi_conditional_payload.py"
VARIANTS = ("en", "es")


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


def event(key="feed", revision=1, variant="en", allowed=True, metadata=True):
    return key, revision, variant, allowed, metadata


FIXTURES = {
    "warm": [event()] * 30,
    "churn": [event(revision=version) for version in range(1, 16)],
    "cold": [event(key=str(index)) for index in range(20)],
    "variants": [event(variant=variant) for variant in ("en", "es", "en", "es")],
    "revocation": [event(), event(), event(allowed=False), event(), event()],
    "metadata-gap": [event(), event(), event(metadata=False), event(metadata=False), event()],
    "updates": [event()] * 6 + [event(revision=2)] * 6,
}


def experiment(events, strategy_type=None, arm=None):
    metrics = dict(requests=0, requests_denied=0, unchanged=0, received_bytes=0, served=0,
                   renders=0, publication_renders=0, hashes=0, publication_hashes=0, publications=0)
    visible = sha256()
    revisions = {}
    state = dict(event=None)
    valid_headers = True
    representations = {}

    def render(key, revision, variant, *, publish=False):
        metrics["publication_renders" if publish else "renders"] += 1
        rows = [{"title": f"{variant}-{revision}-{item}", "summary": (f"{key}-{variant}-{revision}-" * 9)}
                for item in range(20)]
        return dumps(rows, separators=(",", ":")).encode()

    def fingerprint(body, *, publish=False):
        metrics["publication_hashes" if publish else "hashes"] += 1
        return '"' + sha256(body).hexdigest() + '"'

    strategy = strategy_type(arm, VARIANTS, render, fingerprint) if strategy_type else None

    def serve(environ, start_response):
        key, revision, variant, allowed, metadata = state["event"]
        assert environ["PATH_INFO"] == "/feed" and environ["HTTP_ACCEPT_LANGUAGE"] == variant
        tag = None
        if not allowed:
            status, body = "403 Forbidden", b""
        elif strategy:
            status, body, tag = strategy.response(key, revision, variant,
                                                  environ.get("HTTP_IF_NONE_MATCH"), metadata)
        else:
            status, body = "200 OK", render(key, revision, variant)
        response_headers = [("Vary", "Accept-Language"),
                            ("Cache-Control", "private, no-cache" if tag else "no-store")]
        if tag:
            response_headers.append(("ETag", tag))
        if status != "304 Not Modified":
            response_headers.append(("Content-Length", str(len(body))))
        start_response(status, response_headers)
        # A sized one-item response adds Content-Length: 0 to a bodyless 304.
        return iter((body,))

    with make_server("127.0.0.1", 0, serve, handler_class=QuietHandler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": .01}, daemon=True)
        thread.start()
        try:
            for item in events:
                key, revision, variant, allowed, _ = item
                if revisions.get(key) != revision:
                    revisions[key] = revision
                    metrics["publications"] += 1
                    if strategy:
                        strategy.publish(key, revision)
                state["event"] = item
                representation = key, variant
                cached_tag, cached_body = representations.get(representation, (None, None))
                headers = {"Accept-Language": variant}
                if cached_tag is not None:
                    headers["If-None-Match"] = cached_tag
                connection = HTTPConnection("127.0.0.1", server.server_port, timeout=2)
                try:
                    connection.request("GET", "/feed", headers=headers)
                    response = connection.getresponse()
                    body = response.read()
                    tag = response.getheader("ETag")
                    valid_headers &= (response.getheader("Vary") == "Accept-Language"
                                      and response.getheader("Cache-Control") == ("private, no-cache" if tag else "no-store"))
                    metrics["requests"] += 1
                    metrics["received_bytes"] += len(body)
                    if response.status == 304:
                        metrics["unchanged"] += 1
                        valid_headers &= not body and response.getheader("Content-Length") is None and bool(tag) and tag == cached_tag
                        assert cached_body is not None and allowed
                        result = cached_body
                    elif response.status == 403:
                        metrics["requests_denied"] += 1
                        representations.pop(representation, None)
                        result = b"denied"
                        valid_headers &= not tag and not body
                    else:
                        assert response.status == 200 and allowed
                        metrics["served"] += 1
                        result = body
                        if tag:
                            representations[representation] = tag, body
                    visible.update(sha256(result).digest())
                finally:
                    connection.close()
        finally:
            server.shutdown()
            thread.join()
    return dict(metrics, expected_headers=valid_headers, visible_digest=visible.hexdigest())


def measure(contract):
    try:
        from benchmarks.fixtures.conditional_payload import ConditionalPayload
    except ModuleNotFoundError as error:
        if error.name != "benchmarks.fixtures.conditional_payload":
            raise
        ConditionalPayload = None
    return {key: dict(fresh=experiment(FIXTURES[key]),
                      **{arm: experiment(FIXTURES[key], ConditionalPayload, arm)
                         for arm in ("late", "early")} if ConditionalPayload else {})
            for key in contract["scenarios"]}


def compare(rows, baseline, contract):
    for key, row in rows.items():
        fresh, late, early = (row[arm] for arm in ("fresh", "late", "early"))
        if fresh != baseline[key]["fresh"] or set(baseline[key]) != {"fresh"}:
            return False
        for arm, values in row.items():
            if not (values["visible_digest"] == fresh["visible_digest"] and values["expected_headers"]
                    and all(values[metric] == fresh[metric] for metric in ("publications", "requests", "requests_denied"))
                    and [values[field] for field in contract["counts"]] == contract["targets"][key][arm]):
                return False
        if late["received_bytes"] != early["received_bytes"]:
            return False
        shrinks = key in contract["shrinks"]
        if shrinks != (late["received_bytes"] < fresh["received_bytes"]):
            return False
        if not shrinks and late["received_bytes"] != fresh["received_bytes"]:
            return False
    return True


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
