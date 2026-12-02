"""Reuse an identical immutable publication inside one worker instance."""

from benchmarks.fixtures.concurrent_revision import ConcurrentRevisionCache


def coalesce_publications(workers):
    local = {worker: ConcurrentRevisionCache(32) for worker in workers}

    def publish(worker, key, digest, attempt):
        return local[worker].get((key, digest), attempt)

    return publish
