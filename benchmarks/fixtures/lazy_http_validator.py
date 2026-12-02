"""Retain metadata for previously rendered representations in the fixture."""

from collections import OrderedDict


class RetainedValidator:
    def __init__(self, capacity, render, fingerprint):
        self.capacity = capacity
        self.render = render
        self.fingerprint = fingerprint
        self.tags = OrderedDict()
        self.statistics = dict(probes=0, hits=0, writes=0, evicted=0, peak=0)

    def publish(self, key, revision):
        pass

    def response(self, key, revision, variant, client_tag, metadata_available):
        identity = key, revision, variant
        tag = None
        if metadata_available:
            self.statistics["probes"] += 1
            tag = self.tags.get(identity)
            if tag is not None:
                self.tags.move_to_end(identity)
                self.statistics["hits"] += 1
                if tag == client_tag:
                    return "304 Not Modified", b"", tag
        body = self.render(key, revision, variant)
        if tag is None:
            tag = self.fingerprint(body)
            if metadata_available:
                if len(self.tags) == self.capacity:
                    self.tags.popitem(last=False)
                    self.statistics["evicted"] += 1
                self.tags[identity] = tag
                self.statistics["writes"] += 1
                self.statistics["peak"] = max(self.statistics["peak"], len(self.tags))
        if tag == client_tag:
            return "304 Not Modified", b"", tag
        return "200 OK", body, tag
