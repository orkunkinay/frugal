"""Replay real loopback HTTP transfers for route catalog request layouts."""

from contextlib import contextmanager
from gzip import compress, decompress
from hashlib import sha256
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
from random import Random
import sys
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.frozen_checked import run

SUITE = "build-publication-transfer-encoding"
PROTOCOL = "rsi/publication-transfer-encoding-protocol-v1.json"
HARNESS = "benchmarks/rsi_publication_transfer_encoding.py"
SMALL = {"east": ["apple", "pear"], "north": ["beet", "kale", "mint"], "west": ["cherry"]}


def compact_json(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()


def catalog(group_count, per_group, entropy):
    if group_count == 3 and per_group == 0:
        return SMALL
    random = Random(1941)
    return {f"collection-{group:03}": [
        random.randbytes(8).hex() if entropy else f"article-{index:03}"
        for index in range(per_group)
    ] for group in range(group_count)}


def publications(data, truncated):
    reduced = {group: list(items) for group, items in data.items()}
    if truncated:
        reduced[next(reversed(reduced))].pop()
    flat = [dict(group=group, item=item) for group, items in reduced.items() for item in items]
    return {"groups": list(data), **{f"items/{group}": items for group, items in data.items()},
            "flat": flat, "grouped": reduced}


@contextmanager
def origin(contents, threshold):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def do_GET(self):
            raw = compact_json(contents[self.path[1:]])
            enabled = threshold is not None and len(raw) >= threshold and self.headers.get("Accept-Encoding") == "gzip"
            coded = compress(raw, compresslevel=6, mtime=0) if enabled else raw
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(coded)))
            self.send_header("Vary", "Accept-Encoding")
            if enabled:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            self.wfile.write(coded)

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


def observe(data, allowed, layout, threshold, accepts, truncated):
    published = publications(data, truncated)
    coded = raw = calls = compressed = 0
    with origin(published, threshold) as port:
        connection = HTTPConnection("127.0.0.1", port, timeout=2)

        def read(path):
            nonlocal coded, raw, calls, compressed
            connection.request("GET", "/" + path, headers={"Accept-Encoding": accepts})
            response = connection.getresponse()
            body = response.read()
            if response.status != 200 or int(response.getheader("Content-Length")) != len(body):
                raise ValueError("fixture received an invalid response")
            coded += len(body)
            calls += 1
            if response.getheader("Content-Encoding") == "gzip":
                compressed += 1
                body = decompress(body)
            raw += len(body)
            return json.loads(body)

        try:
            if layout == "top-down":
                groups = read("groups")
                records = [(group, item) for group in groups if group in allowed for item in read(f"items/{group}")]
            elif layout == "flat":
                records = [(row["group"], row["item"]) for row in read(layout) if row["group"] in allowed]
            else:
                records = [(group, item) for group, items in read(layout).items()
                           if group in allowed for item in items]
        finally:
            connection.close()
    expected = [(group, item) for group in allowed for item in data[group]]
    return dict(calls=calls, raw_bytes=raw, response_body_bytes=coded, compressed_responses=compressed,
                records=len(records), output_matches=sorted(records) == sorted(expected),
                output_sha256=sha256(compact_json(sorted(records))).hexdigest())


def measure(contract):
    layouts = ("top-down",) if "--baseline-only" in sys.argv else ("flat", "grouped")
    rows = {}
    for name, case in contract["cases"].items():
        data = catalog(*case["catalog"])
        chosen = list(data)[:case.get("first_groups", len(data))]
        accepts = "gzip" if case.get("gzip", True) else "identity"
        rows[name] = {layout: observe(data, chosen, layout, case.get("threshold"), accepts,
                                      case.get("truncated", False))
                      for layout in layouts}
    return rows


def compare(rows, baseline, contract):
    for name, target in contract["verdicts"].items():
        original = baseline[name]["top-down"]
        if (original["calls"] != target["old_calls"] or not original["output_matches"]
                or original["compressed_responses"] != target["old_compressed"]):
            return False
        for variant, row in rows[name].items():
            if row["calls"] != 1 or row["output_matches"] != target["matched"]:
                return False
            if (row["output_sha256"] == original["output_sha256"]) != target["matched"]:
                return False
            change = row["response_body_bytes"] - original["response_body_bytes"]
            relation = target["encoded_body"][variant]
            if not {"smaller": change < 0, "larger": change > 0, "within-eight": abs(change) <= 8}[relation]:
                return False
            if "compressed" in target and row["compressed_responses"] != target["compressed"]:
                return False
        if rows[name]["grouped"]["raw_bytes"] >= rows[name]["flat"]["raw_bytes"]:
            return False
    old = baseline["small-identity"]["top-down"]
    return old["raw_bytes"] == 71 and rows["small-identity"]["flat"]["raw_bytes"] == 193


if __name__ == "__main__":
    run(ROOT, SUITE, PROTOCOL, HARNESS, measure, compare, description=__doc__)
