"""Benchmark-only index publication after repeat demand."""

from collections import OrderedDict

from benchmarks.fixtures.r2_listing_index import versioned_index


class DemandIndex:
    def __init__(self, threshold, capacity):
        self.threshold = threshold
        self.capacity = capacity
        self.hints = OrderedDict()
        self.peak_scopes = 0
        self.evictions = 0

    def publish(self, bucket, scope):
        # Updates advance the authoritative revision without speculative publication.
        pass

    def read(self, bucket, scope):
        revision = bucket.revisions[scope]
        prior, reads = self.hints.pop(scope, (None, 0))
        if len(self.hints) == self.capacity:
            self.hints.popitem(last=False)
            self.evictions += 1
        if prior != revision:
            reads = 0
        if reads >= self.threshold:
            result, fallback = versioned_index.read(bucket, scope)
            if fallback:
                versioned_index.publish(bucket, scope)
        else:
            result = bucket.list_current(scope)
            fallback = True
            reads += 1
            if reads == self.threshold:
                versioned_index.publish(bucket, scope)
        self.hints[scope] = revision, reads
        self.peak_scopes = max(self.peak_scopes, len(self.hints))
        return result, fallback
