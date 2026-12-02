"""Benchmark-only versioned key index over an authoritative writer fixture."""

import json


class VersionedIndex:
    def publish(self, bucket, scope):
        bucket.write_index(scope)

    def read(self, bucket, scope):
        raw = bucket.fetch_index(scope)
        if raw is not None:
            document = json.loads(raw)
            if document["version"] == bucket.revisions[scope]:
                return document["items"], False
        return bucket.list_current(scope), True


versioned_index = VersionedIndex()
