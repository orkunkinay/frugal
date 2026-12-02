"""Benchmark-only retention of exact compressed bodies and identity decisions."""

from collections import OrderedDict


class RetainedEncoding:
    def __init__(self, entry_limit, byte_limit, encode):
        self.entry_limit = entry_limit
        self.byte_limit = byte_limit
        self.encode = encode
        self.entries = OrderedDict()
        self.encoded_bytes = 0
        self.statistics = dict(probes=0, hits=0, writes=0, evictions=0, oversize=0)

    def choose(self, version, body, accepts_gzip):
        if not accepts_gzip:
            return None
        if version is None or not self.entry_limit:
            return self.encode(body)
        self.statistics["probes"] += 1
        if version in self.entries:
            self.entries.move_to_end(version)
            self.statistics["hits"] += 1
            return self.entries[version]
        encoded = self.encode(body)
        size = len(encoded) if encoded is not None else 0
        if size > self.byte_limit:
            self.statistics["oversize"] += 1
            return encoded
        while len(self.entries) == self.entry_limit or self.encoded_bytes + size > self.byte_limit:
            _, removed = self.entries.popitem(last=False)
            if removed is not None:
                self.encoded_bytes -= len(removed)
            self.statistics["evictions"] += 1
        self.entries[version] = encoded
        self.encoded_bytes += size
        self.statistics["writes"] += 1
        return encoded
